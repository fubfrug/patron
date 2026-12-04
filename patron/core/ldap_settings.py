"""LDAP sign-in settings, read from `PATRON_LDAP_*` environment variables.

`patron/settings.py` reads them once at startup into `settings.LDAP`, so a broken setting stops
Patron from starting. This module imports no models, so the settings module can import it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

TLS_SCHEME = "ldaps://"
DEFAULT_USER_FILTER = "(uid={username})"
DEFAULT_EMAIL_ATTRIBUTE = "mail"
DEFAULT_GROUPS_ATTRIBUTE = "memberOf"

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
    user_filter: str = DEFAULT_USER_FILTER
    email_attribute: str = DEFAULT_EMAIL_ATTRIBUTE
    groups_attribute: str = DEFAULT_GROUPS_ATTRIBUTE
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
    if not url.startswith(("ldap://", TLS_SCHEME)):
        raise ValueError("PATRON_LDAP_URL must start with ldap:// or ldaps://.")
    if not url.startswith(TLS_SCHEME) and not start_tls:
        raise ValueError("PATRON_LDAP_URL must start with ldaps://, or set PATRON_LDAP_START_TLS.")
    user_filter = environment.get("PATRON_LDAP_USER_FILTER", DEFAULT_USER_FILTER)
    if USERNAME_PLACEHOLDER not in user_filter:
        raise ValueError(f"PATRON_LDAP_USER_FILTER must contain {USERNAME_PLACEHOLDER}.")
    return LdapSettings(
        name=environment.get("PATRON_LDAP_NAME", "your directory"),
        url=url,
        bind_dn=_required(environment, "PATRON_LDAP_BIND_DN"),
        bind_password=_required_password(environment, "PATRON_LDAP_BIND_PASSWORD"),
        user_search_base=_required(environment, "PATRON_LDAP_USER_SEARCH_BASE"),
        user_filter=user_filter,
        email_attribute=environment.get("PATRON_LDAP_EMAIL_ATTRIBUTE", DEFAULT_EMAIL_ATTRIBUTE),
        groups_attribute=environment.get("PATRON_LDAP_GROUPS_ATTRIBUTE", DEFAULT_GROUPS_ATTRIBUTE),
        start_tls=start_tls,
    )


def _required(environment: Mapping[str, str], name: str) -> str:
    value = environment.get(name, "").strip()
    if not value:
        raise ValueError(f"LDAP sign-in needs {name}.")
    return value


def _required_password(environment: Mapping[str, str], name: str) -> str:
    """Return the password exactly as set. Spaces at either end can be part of a password."""
    value = environment.get(name, "")
    if not value.strip():
        raise ValueError(f"LDAP sign-in needs {name}.")
    return value
