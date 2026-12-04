"""The OIDC adapter: the real provider behind the OIDC outgoing port.

It runs the authorization code flow with PKCE against any OpenID Connect provider, checks the
ID token, and turns its claims into one `ExternalIdentity`. Google and Microsoft are presets.
The settings come from `PATRON_OIDC_*` environment variables; with none set, OIDC is off.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import jwt
from django.http import Http404

from patron.core.external_identity import ExternalIdentity, SignInRefusedError

logger = logging.getLogger(__name__)

# Fetches a JSON document. With a form, it POSTs the form; without one, it GETs the URL.
FetchJson = Callable[[str, Mapping[str, str] | None], Mapping[str, object]]

HTTP_TIMEOUT_SECONDS = 10
UNREACHABLE = "Patron could not reach the sign-in provider. Try again in a few minutes."
BAD_TOKEN = "The sign-in provider's answer did not check out. Try again."

# The values of PATRON_OIDC_PROVIDER. "generic" is any provider named by PATRON_OIDC_ISSUER.
PRESETS = ("google", "microsoft", "generic")


class OidcPort(Protocol):
    """The outgoing port the sign-in pages use. Tests put a fake adapter behind it."""

    name: str

    def authorization_url(
        self, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str: ...

    def identity_for(
        self, code: str, redirect_uri: str, nonce: str, code_verifier: str
    ) -> ExternalIdentity: ...


@dataclass(frozen=True)
class OidcSettings:
    """One provider's settings.

    `issuer_verifies_email` is for a provider whose address claim is managed by the
    organization's own directory, such as Microsoft's sign-in name in a pinned tenant.
    """

    name: str
    issuer: str
    client_id: str
    client_secret: str
    groups_claim: str = "groups"
    email_claim: str = "email"
    issuer_verifies_email: bool = False


def provider_settings(environment: Mapping[str, str]) -> OidcSettings | None:
    """Read the provider's settings, or return None when `PATRON_OIDC_PROVIDER` is not set.

    Raises:
        ValueError: the settings name an unknown provider or leave out a required value.
    """
    preset = environment.get("PATRON_OIDC_PROVIDER", "")
    if not preset:
        return None
    if preset not in PRESETS:
        raise ValueError(f"PATRON_OIDC_PROVIDER must be one of {', '.join(PRESETS)}, not {preset}.")
    client = {
        "client_id": _required(environment, "PATRON_OIDC_CLIENT_ID"),
        "client_secret": environment.get("PATRON_OIDC_CLIENT_SECRET", ""),
        "groups_claim": environment.get("PATRON_OIDC_GROUPS_CLAIM", "groups"),
    }
    if preset == "google":
        return OidcSettings(name="Google", issuer="https://accounts.google.com", **client)
    if preset == "microsoft":
        tenant = _required(environment, "PATRON_OIDC_TENANT")
        issuer = f"https://login.microsoftonline.com/{tenant}/v2.0"
        return OidcSettings(
            name="Microsoft",
            issuer=issuer,
            email_claim="preferred_username",
            issuer_verifies_email=True,
            **client,
        )
    issuer = _required(environment, "PATRON_OIDC_ISSUER").rstrip("/")
    name = environment.get("PATRON_OIDC_NAME", "your organization")
    return OidcSettings(name=name, issuer=issuer, **client)


def configured_provider() -> OidcProvider:
    """Return the provider the environment configures. Without one, the OIDC pages are 404."""
    settings = provider_settings(os.environ)
    if settings is None:
        raise Http404("OIDC sign-in is not set up.")
    return OidcProvider(settings)


class OidcProvider:
    """The OIDC adapter for one provider. It fetches the provider's discovery document."""

    def __init__(self, settings: OidcSettings, fetch_json: FetchJson | None = None) -> None:
        self.settings = settings
        self.name = settings.name
        self._fetch_json = fetch_json or _fetch_json

    def authorization_url(
        self, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str:
        query = {
            "response_type": "code",
            "client_id": self.settings.client_id,
            "redirect_uri": redirect_uri,
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{self._discovery()['authorization_endpoint']}?{urlencode(query)}"

    def identity_for(
        self, code: str, redirect_uri: str, nonce: str, code_verifier: str
    ) -> ExternalIdentity:
        """Trade the code for an ID token, check the token, and return who it names."""
        discovery = self._discovery()
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self.settings.client_id,
            "client_secret": self.settings.client_secret,
            "code_verifier": code_verifier,
        }
        tokens = self._fetch(str(discovery["token_endpoint"]), form)
        claims = self._checked_claims(tokens.get("id_token"), discovery, nonce)
        return self._identity(claims)

    def _discovery(self) -> Mapping[str, object]:
        url = f"{self.settings.issuer}/.well-known/openid-configuration"
        discovery = self._fetch(url)
        if discovery.get("issuer") != self.settings.issuer:
            logger.warning(f"The discovery document at {url} names another issuer.")
            raise SignInRefusedError(BAD_TOKEN)
        return discovery

    def _checked_claims(
        self, id_token: object, discovery: Mapping[str, object], nonce: str
    ) -> Mapping[str, object]:
        """Check the ID token's signature, issuer, audience, expiry, and nonce."""
        if not isinstance(id_token, str):
            raise SignInRefusedError(BAD_TOKEN)
        keys = jwt.PyJWKSet.from_dict(self._fetch(str(discovery["jwks_uri"])))
        try:
            key_id = jwt.get_unverified_header(id_token).get("kid")
            key = next(key for key in keys.keys if key.key_id == key_id)
            claims = jwt.decode(
                id_token,
                key,
                algorithms=["RS256"],
                audience=self.settings.client_id,
                issuer=self.settings.issuer,
                options={"require": ["iss", "aud", "sub", "exp", "iat", "nonce"]},
            )
        except (jwt.PyJWTError, StopIteration) as error:
            logger.warning(f"Refused an ID token from {self.settings.issuer}: {error}")
            raise SignInRefusedError(BAD_TOKEN) from error
        if claims["nonce"] != nonce:
            raise SignInRefusedError(BAD_TOKEN)
        return claims

    def _identity(self, claims: Mapping[str, object]) -> ExternalIdentity:
        groups = claims.get(self.settings.groups_claim)
        verified = self.settings.issuer_verifies_email or claims.get("email_verified") is True
        return ExternalIdentity(
            issuer=self.settings.issuer,
            subject=str(claims["sub"]),
            email=str(claims.get(self.settings.email_claim, "")).strip().lower(),
            email_verified=verified,
            directory_groups=frozenset(str(name) for name in groups or ()),
            mfa="mfa" in (claims.get("amr") or ()),
        )

    def _fetch(self, url: str, form: Mapping[str, str] | None = None) -> Mapping[str, object]:
        return self._fetch_json(url, form)


def _fetch_json(url: str, form: Mapping[str, str] | None = None) -> Mapping[str, object]:
    """Fetch a JSON object from the provider. A failure refuses the sign-in."""
    data = urlencode(form).encode() if form is not None else None
    request = Request(url, data=data, headers={"Accept": "application/json"})
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            document = json.load(response)
    except (URLError, TimeoutError, ValueError) as error:
        logger.warning(f"Could not fetch {url} from the sign-in provider: {error}")
        raise SignInRefusedError(UNREACHABLE) from error
    if not isinstance(document, dict):
        raise SignInRefusedError(UNREACHABLE)
    return document


def _required(environment: Mapping[str, str], name: str) -> str:
    value = environment.get(name, "").strip()
    if not value:
        raise ValueError(f"OIDC sign-in needs {name}.")
    return value
