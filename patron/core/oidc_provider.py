"""The OIDC adapter: the real provider behind the OIDC outgoing port.

It runs the authorization code flow with PKCE against any OpenID Connect provider, checks the
ID token, and turns its claims into one `ExternalIdentity`. The settings, with the Google and
Microsoft presets, are in `oidc_settings`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import jwt
from django.conf import settings

from patron.core.external_identity import ExternalIdentity, SignInRefusedError
from patron.core.oidc_settings import OidcSettings

logger = logging.getLogger(__name__)

# Fetches a JSON document. With a form, it POSTs the form; without one, it GETs the URL.
FetchJson = Callable[[str, Mapping[str, str] | None], Mapping[str, object]]

HTTP_TIMEOUT_SECONDS = 10
UNREACHABLE = "Patron could not reach the sign-in provider. Try again in a few minutes."
BAD_TOKEN = "The sign-in provider's answer did not check out. Try again."


def configured_provider() -> OidcProvider | None:
    """Return the adapter for the provider in `settings.OIDC`, or None when OIDC is off."""
    if settings.OIDC is None:
        return None
    return OidcProvider(settings.OIDC)


class OidcProvider:
    """The OIDC adapter for one provider. It fetches the provider's discovery document."""

    def __init__(self, oidc: OidcSettings, fetch_json: FetchJson | None = None) -> None:
        self.settings = oidc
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
        tokens = self._fetch_json(str(discovery["token_endpoint"]), form)
        claims = self._checked_claims(tokens.get("id_token"), discovery, nonce)
        return self._identity(claims)

    def _discovery(self) -> Mapping[str, object]:
        url = f"{self.settings.issuer}/.well-known/openid-configuration"
        discovery = self._fetch_json(url, None)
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
        keys = jwt.PyJWKSet.from_dict(self._fetch_json(str(discovery["jwks_uri"]), None))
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
        verified = self.settings.issuer_verifies_email or claims.get("email_verified") is True
        amr = claims.get("amr")
        return ExternalIdentity(
            issuer=self.settings.issuer,
            subject=str(claims["sub"]),
            email=str(claims.get(self.settings.email_claim, "")),
            email_verified=verified,
            directory_groups=self._directory_groups(claims),
            mfa=isinstance(amr, list) and "mfa" in amr,
        )

    def _directory_groups(self, claims: Mapping[str, object]) -> frozenset[str]:
        """Read the groups claim, which must be a list of names. Anything else is refused.

        Reading a string or an object as a list would invent group names, and a made-up name
        could match a mapped Group.
        """
        groups = claims.get(self.settings.groups_claim, [])
        if not isinstance(groups, list) or not all(isinstance(name, str) for name in groups):
            logger.warning(f"Refused a malformed {self.settings.groups_claim} claim.")
            raise SignInRefusedError(BAD_TOKEN)
        return frozenset(groups)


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
