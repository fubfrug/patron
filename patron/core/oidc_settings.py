"""OIDC sign-in settings, read from `PATRON_OIDC_*` environment variables.

`patron/settings.py` reads them once at startup into `settings.OIDC`, so a broken setting stops
Patron from starting. This module imports no models, so the settings module can import it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

# The values of PATRON_OIDC_PROVIDER. "generic" is any provider named by PATRON_OIDC_ISSUER.
PRESETS = ("google", "microsoft", "generic")


@dataclass(frozen=True)
class OidcSettings:
    """One provider's settings.

    `issuer_verifies_email` is for a provider whose address claim is managed by the
    organization's own directory, such as Microsoft's sign-in name in a pinned tenant.
    `require_mfa` refuses a sign-in unless the provider reports multi-factor authentication.
    """

    name: str
    issuer: str
    client_id: str
    # Left out of repr, so the secret can't reach a log or an error page.
    client_secret: str = field(repr=False)
    groups_claim: str = "groups"
    email_claim: str = "email"
    issuer_verifies_email: bool = False
    require_mfa: bool = False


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
        "require_mfa": environment.get("PATRON_OIDC_REQUIRE_MFA", "false").lower() == "true",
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


def _required(environment: Mapping[str, str], name: str) -> str:
    value = environment.get(name, "").strip()
    if not value:
        raise ValueError(f"OIDC sign-in needs {name}.")
    return value
