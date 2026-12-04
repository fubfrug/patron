"""The LDAP adapter: the real directory behind the LDAP outgoing port.

It binds as Patron's service account to find the person's entry, then binds as the person to
check their password, and turns the entry into one `ExternalIdentity`. The settings are in
`ldap_settings`.
"""

from __future__ import annotations

import logging
import ssl
from collections.abc import Callable

from django.conf import settings
from ldap3 import Connection, Server, Tls
from ldap3.abstract.entry import Entry
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from patron.core.external_identity import ExternalIdentity, SignInRefusedError
from patron.core.ldap_settings import USERNAME_PLACEHOLDER, LdapSettings

logger = logging.getLogger(__name__)

# Opens a connection to the directory that will bind as the given DN with the given password.
# The connection is not yet bound.
Connect = Callable[[str, str], Connection]

TIMEOUT_SECONDS = 10
WRONG_CREDENTIALS = "That username or password is not right."
UNREACHABLE = "Patron could not reach your directory. Try again in a few minutes."
NO_ADDRESS = (
    "Your directory entry has no email address, so Patron can't make your account."
    " Ask your directory administrator to add one."
)


def configured_directory() -> LdapDirectory | None:
    """Return the adapter for the directory in `settings.LDAP`, or None when LDAP is off."""
    if settings.LDAP is None:
        return None
    return LdapDirectory(settings.LDAP)


def ldap_server(ldap: LdapSettings) -> Server:
    """Return the directory's server. TLS, from `ldaps://` or StartTLS, checks the certificate."""
    tls = Tls(validate=ssl.CERT_REQUIRED)
    return Server(ldap.url, tls=tls, connect_timeout=TIMEOUT_SECONDS)


def ldap_connection(ldap: LdapSettings, user: str, password: str) -> Connection:
    """Return an unbound connection to the directory, upgraded with StartTLS if set.

    It follows no referrals. ldap3 would otherwise bind to the referred host with the same
    password, to any host and without TLS when the first connection used `ldaps://`.
    """
    connection = Connection(
        ldap_server(ldap),
        user=user,
        password=password,
        auto_referrals=False,
        receive_timeout=TIMEOUT_SECONDS,
        raise_exceptions=False,
    )
    if ldap.start_tls:
        connection.open()
        connection.start_tls()
    return connection


class LdapDirectory:
    """The LDAP adapter for one directory."""

    def __init__(self, ldap: LdapSettings, connect: Connect | None = None) -> None:
        self.settings = ldap
        self._connect = connect or self._connect_to_directory

    def identity_for(self, username: str, password: str) -> ExternalIdentity:
        """Check the person's password and return who the directory says they are.

        A wrong username and a wrong password get the same answer, so the page doesn't say
        which usernames exist. An empty password is refused before any bind, because many
        directories accept an empty password as an anonymous bind.
        """
        if not username or not password:
            raise SignInRefusedError(WRONG_CREDENTIALS)
        try:
            entry = self._find_person(username)
            self._check_password(entry.entry_dn, password)
        except LDAPException as error:
            logger.warning(f"Could not reach the directory at {self.settings.url}: {error}")
            raise SignInRefusedError(UNREACHABLE) from error
        return self._identity(entry)

    def _find_person(self, username: str) -> Entry:
        """Return the one entry the username names. No entry, or several, is refused.

        A failed bind as the service account is a broken setup, not a wrong password, so it
        raises `LDAPException` and the person is told the directory is unreachable.
        """
        user_filter = self.settings.user_filter.replace(
            USERNAME_PLACEHOLDER, escape_filter_chars(username)
        )
        attributes = [self.settings.email_attribute, self.settings.groups_attribute]
        connection = self._connect(self.settings.bind_dn, self.settings.bind_password)
        try:
            if not connection.bind():
                raise LDAPException(f"The service account could not bind: {connection.result}")
            connection.search(self.settings.user_search_base, user_filter, attributes=attributes)
            entries = connection.entries
        finally:
            connection.unbind()
        if len(entries) != 1:
            raise SignInRefusedError(WRONG_CREDENTIALS)
        return entries[0]

    def _check_password(self, dn: str, password: str) -> None:
        connection = self._connect(dn, password)
        try:
            if not connection.bind():
                raise SignInRefusedError(WRONG_CREDENTIALS)
        finally:
            connection.unbind()

    def _identity(self, entry: Entry) -> ExternalIdentity:
        """Read the entry. The organization runs the directory, so its address counts as checked.

        The subject is the entry's DN. If the directory renames the entry, the person gets a new
        external account, which their existing address then blocks until an Admin steps in.
        """
        emails = _values(entry, self.settings.email_attribute)
        email = emails[0] if emails else ""
        if not email.strip():
            raise SignInRefusedError(NO_ADDRESS)
        return ExternalIdentity(
            issuer=self.settings.url,
            subject=entry.entry_dn,
            email=email,
            email_verified=True,
            directory_groups=frozenset(_values(entry, self.settings.groups_attribute)),
            mfa=False,
            requires_two_step=True,
        )

    def _connect_to_directory(self, user: str, password: str) -> Connection:
        return ldap_connection(self.settings, user, password)


def _values(entry: Entry, attribute: str) -> list[str]:
    """Return an attribute's values, or an empty list when the entry lacks the attribute."""
    if attribute not in entry.entry_attributes:
        return []
    return [str(value) for value in entry[attribute].values]
