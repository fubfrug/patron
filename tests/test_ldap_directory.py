"""The real LDAP adapter and its settings, against `ldap3`'s offline mock directory."""

from __future__ import annotations

import ssl

import pytest
from ldap3 import MOCK_SYNC, Connection, Server

from patron.core.external_identity import ExternalIdentity, SignInRefusedError
from patron.core.ldap_directory import LdapDirectory, ldap_connection, ldap_server
from patron.core.ldap_settings import LdapSettings, ldap_settings

URL = "ldaps://ldap.example.org"
SERVICE_DN = "cn=patron,dc=example,dc=org"
PEOPLE = "ou=people,dc=example,dc=org"
ANA_DN = f"uid=ana,{PEOPLE}"
STAFF_DN = "cn=staff,ou=groups,dc=example,dc=org"

ENVIRONMENT = {
    "PATRON_LDAP_URL": URL,
    "PATRON_LDAP_BIND_DN": SERVICE_DN,
    "PATRON_LDAP_BIND_PASSWORD": "service-secret",
    "PATRON_LDAP_USER_SEARCH_BASE": PEOPLE,
}


def settings_with(**changes: str) -> LdapSettings:
    return ldap_settings({**ENVIRONMENT, **changes})


def person(uid: str, **attributes: object) -> dict[str, object]:
    return {"objectClass": "inetOrgPerson", "uid": uid, "userPassword": "secret", **attributes}


@pytest.fixture
def server() -> Server:
    """A mock directory that holds the service account and Ana, a member of staff."""
    server = Server("mock")
    setup = Connection(server, client_strategy=MOCK_SYNC)
    setup.strategy.add_entry(
        SERVICE_DN, {"objectClass": "person", "userPassword": "service-secret"}
    )
    ana = person("ana", mail="Ana@Example.org", memberOf=[STAFF_DN, "cn=all,dc=example,dc=org"])
    setup.strategy.add_entry(ANA_DN, ana)
    return server


def directory(server: Server, **setting_changes: str) -> LdapDirectory:
    def connect(user: str, password: str) -> Connection:
        return Connection(server, user=user, password=password, client_strategy=MOCK_SYNC)

    return LdapDirectory(settings_with(**setting_changes), connect=connect)


def add_person(server: Server, dn: str, **attributes: object) -> None:
    Connection(server, client_strategy=MOCK_SYNC).strategy.add_entry(dn, attributes)


def test_the_right_password_gives_the_identity_with_its_groups(server: Server) -> None:
    identity = directory(server).identity_for("ana", "secret")

    assert identity == ExternalIdentity(
        issuer=URL,
        subject=ANA_DN,
        email="Ana@Example.org",
        email_verified=True,
        directory_groups=frozenset({STAFF_DN, "cn=all,dc=example,dc=org"}),
        mfa=False,
        requires_two_step=True,
    )


@pytest.mark.parametrize(
    ("username", "password"), [("ana", "wrong"), ("nobody", "secret"), ("ana", "")]
)
def test_a_wrong_username_or_password_is_refused_the_same_way(
    server: Server, username: str, password: str
) -> None:
    with pytest.raises(SignInRefusedError, match="username or password is not right"):
        directory(server).identity_for(username, password)


@pytest.mark.parametrize("username", ["an*", "*", "ana)(uid=ana"])
def test_a_username_is_matched_literally_not_as_a_filter(server: Server, username: str) -> None:
    with pytest.raises(SignInRefusedError, match="username or password is not right"):
        directory(server).identity_for(username, "secret")


def test_a_username_that_matches_two_entries_is_refused(server: Server) -> None:
    add_person(server, f"uid=ana,ou=other,{PEOPLE}", **person("ana", mail="ana2@example.org"))

    with pytest.raises(SignInRefusedError, match="username or password is not right"):
        directory(server).identity_for("ana", "secret")


def test_an_entry_without_an_address_is_refused(server: Server) -> None:
    add_person(server, f"uid=cy,{PEOPLE}", **person("cy"))

    with pytest.raises(SignInRefusedError, match="no email address"):
        directory(server).identity_for("cy", "secret")


def test_a_person_in_no_group_has_no_directory_groups(server: Server) -> None:
    add_person(server, f"uid=di,{PEOPLE}", **person("di", mail="di@example.org"))

    assert directory(server).identity_for("di", "secret").directory_groups == frozenset()


def test_the_filter_and_attributes_are_settings(server: Server) -> None:
    add_person(
        server,
        f"cn=Eve,{PEOPLE}",
        **person("ignored", sAMAccountName="eve", userPrincipalName="eve@example.org"),
        isMemberOf=[STAFF_DN],
    )
    custom = directory(
        server,
        PATRON_LDAP_USER_FILTER="(sAMAccountName={username})",
        PATRON_LDAP_EMAIL_ATTRIBUTE="userPrincipalName",
        PATRON_LDAP_GROUPS_ATTRIBUTE="isMemberOf",
    )

    identity = custom.identity_for("eve", "secret")

    assert identity.email == "eve@example.org"
    assert identity.directory_groups == frozenset({STAFF_DN})


def test_a_service_account_that_cannot_bind_refuses_the_sign_in(server: Server) -> None:
    broken = directory(server, PATRON_LDAP_BIND_PASSWORD="not the service password")

    with pytest.raises(SignInRefusedError, match="could not reach"):
        broken.identity_for("ana", "secret")


def test_the_server_requires_a_valid_certificate() -> None:
    server = ldap_server(settings_with())

    assert server.ssl is True
    assert server.tls.validate == ssl.CERT_REQUIRED


def test_start_tls_also_requires_a_valid_certificate() -> None:
    server = ldap_server(
        settings_with(PATRON_LDAP_URL="ldap://ldap.example.org", PATRON_LDAP_START_TLS="true")
    )

    assert server.ssl is False
    assert server.tls.validate == ssl.CERT_REQUIRED


def test_the_connection_follows_no_referrals() -> None:
    """A referral could send the bind password to another host, maybe without TLS."""
    connection = ldap_connection(settings_with(), SERVICE_DN, "service-secret")

    assert connection.auto_referrals is False


def test_the_bind_password_is_kept_exactly_with_its_spaces() -> None:
    ldap = settings_with(PATRON_LDAP_BIND_PASSWORD="  service secret  ")

    assert ldap.bind_password == "  service secret  "


def test_no_url_means_ldap_is_off() -> None:
    assert ldap_settings({}) is None


@pytest.mark.parametrize(
    "changes",
    [
        {"PATRON_LDAP_URL": "ldap://ldap.example.org"},
        {"PATRON_LDAP_URL": "https://ldap.example.org"},
        {"PATRON_LDAP_BIND_DN": ""},
        {"PATRON_LDAP_BIND_PASSWORD": ""},
        {"PATRON_LDAP_USER_SEARCH_BASE": ""},
        {"PATRON_LDAP_USER_FILTER": "(uid=ana)"},
    ],
)
def test_an_unsafe_or_incomplete_setting_stops_with_a_clear_message(
    changes: dict[str, str],
) -> None:
    with pytest.raises(ValueError, match="PATRON_LDAP_"):
        settings_with(**changes)


def test_the_bind_password_stays_out_of_the_settings_repr() -> None:
    assert "service-secret" not in repr(settings_with())
