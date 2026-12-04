"""The LDAP adapter: the real directory behind the LDAP outgoing port."""

from __future__ import annotations

from django.conf import settings

from patron.core.external_identity import ExternalIdentity
from patron.core.ldap_settings import LdapSettings


def configured_directory() -> LdapDirectory | None:
    """Return the adapter for the directory in `settings.LDAP`, or None when LDAP is off."""
    if settings.LDAP is None:
        return None
    return LdapDirectory(settings.LDAP)


class LdapDirectory:
    def __init__(self, ldap: LdapSettings) -> None:
        self.settings = ldap

    def identity_for(self, username: str, password: str) -> ExternalIdentity:
        raise NotImplementedError
