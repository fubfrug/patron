"""LDAP sign-in settings, read from `PATRON_LDAP_*` environment variables.

`patron/settings.py` reads them once at startup into `settings.LDAP`, so a broken setting stops
Patron from starting. This module imports no models, so the settings module can import it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

# The URL schemes of an LDAP directory. An LDAP account's issuer is its directory's URL, so
# these also tell an LDAP account from an OIDC one, whose issuer is an https URL.
LDAP_SCHEMES = ("ldap://", "ldaps://")

# The placeholder in PATRON_LDAP_USER_FILTER that the escaped username replaces.
USERNAME_PLACEHOLDER = "{username}"


@dataclass(frozen=True)
class LdapSettings:
    """One directory's settings.

    Patron binds as `bind_dn` to find the person under `user_search_base` with `user_filter`,
    then binds as the person to check their password. `start_tls` upgrades an `ldap://`
    connection to TLS. Without it, the URL must be `ldaps://`, so a password never crosses
    the network in the clear.
    """

    name: str
    url: str
    bind_dn: str
    # Left out of repr, so the password can't reach a log or an error page.
    bind_password: str = field(repr=False)
    user_search_base: str
    user_filter: str = "(uid={username})"
    email_attribute: str = "mail"
    groups_attribute: str = "memberOf"
    start_tls: bool = False


def ldap_settings(environment: Mapping[str, str]) -> LdapSettings | None:
    """Read the directory's settings, or return None when `PATRON_LDAP_URL` is not set.

    Raises:
        ValueError: a required value is missing, the filter has no username placeholder,
            or the connection would send passwords without TLS.
    """
    url = environment.get("PATRON_LDAP_URL", "").strip()
    if not url:
        return None
    start_tls = environment.get("PATRON_LDAP_START_TLS", "false").lower() == "true"
    if not url.startswith(LDAP_SCHEMES):
        raise ValueError("PATRON_LDAP_URL must start with ldap:// or ldaps://.")
    if not url.startswith("ldaps://") and not start_tls:
        raise ValueError("PATRON_LDAP_URL must start with ldaps://, or set PATRON_LDAP_START_TLS.")
    user_filter = environment.get("PATRON_LDAP_USER_FILTER", "(uid={username})")
    if USERNAME_PLACEHOLDER not in user_filter:
        raise ValueError(f"PATRON_LDAP_USER_FILTER must contain {USERNAME_PLACEHOLDER}.")
    return LdapSettings(
        name=environment.get("PATRON_LDAP_NAME", "your directory"),
        url=url,
        bind_dn=_required(environment, "PATRON_LDAP_BIND_DN"),
        bind_password=_required(environment, "PATRON_LDAP_BIND_PASSWORD"),
        user_search_base=_required(environment, "PATRON_LDAP_USER_SEARCH_BASE"),
        user_filter=user_filter,
        email_attribute=environment.get("PATRON_LDAP_EMAIL_ATTRIBUTE", "mail"),
        groups_attribute=environment.get("PATRON_LDAP_GROUPS_ATTRIBUTE", "memberOf"),
        start_tls=start_tls,
    )


def _required(environment: Mapping[str, str], name: str) -> str:
    value = environment.get(name, "").strip()
    if not value:
        raise ValueError(f"LDAP sign-in needs {name}.")
    return value
