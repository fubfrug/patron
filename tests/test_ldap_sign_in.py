"""LDAP sign-in through the pages, with a fake LDAP adapter in place of a real directory."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from patron.core import ldap_pages
from patron.core.crm import Crm
from patron.core.external_identity import (
    ExternalIdentity,
    SignInRefusedError,
    sign_in_external,
)
from patron.core.ldap_settings import LdapSettings
from patron.core.models import Group
from patron.core.permissions import CONTACT_WRITE

LDAP_URL = "ldaps://ldap.example.org"
STAFF_DN = "cn=staff,ou=groups,dc=example,dc=org"
PASSWORD = "the directory password"


def identity(email: str = "ana@example.org", **changes: object) -> ExternalIdentity:
    base = ExternalIdentity(
        issuer=LDAP_URL,
        subject=f"uid={email.split('@')[0]},ou=people,dc=example,dc=org",
        email=email,
        email_verified=True,
        directory_groups=frozenset({STAFF_DN}),
        mfa=False,
        requires_two_step=True,
    )
    return replace(base, **changes)


@dataclass
class FakeLdapDirectory:
    """Knows one person by username and password, and hands back the identity a test chose."""

    identity: ExternalIdentity
    username: str = "ana"
    tried: list[str] = field(default_factory=list)

    def identity_for(self, username: str, password: str) -> ExternalIdentity:
        self.tried.append(username)
        if username != self.username or password != PASSWORD:
            raise SignInRefusedError("That username or password is not right.")
        return self.identity


LDAP_SETTINGS = LdapSettings(
    name="Example Directory",
    url=LDAP_URL,
    bind_dn="cn=patron,dc=example,dc=org",
    bind_password="bind-secret",
    user_search_base="ou=people,dc=example,dc=org",
)


@pytest.fixture
def directory(monkeypatch: pytest.MonkeyPatch, settings: object) -> FakeLdapDirectory:
    settings.LDAP = LDAP_SETTINGS
    fake = FakeLdapDirectory(identity())
    monkeypatch.setattr(ldap_pages, "configured_directory", lambda: fake)
    return fake


@pytest.fixture
def mapped_group(admin_crm: Crm) -> Group:
    """The Group "Staff", which holds the Staff preset and maps the LDAP group of staff."""
    [staff_preset] = [role for role in admin_crm.list_roles() if role.name == "Staff"]
    return admin_crm.create_group(
        "Staff", role_ids=[staff_preset.id], member_ids=[], directory_groups=[STAFF_DN]
    )


def sign_in(client: Client, username: str = "ana", password: str = PASSWORD) -> object:
    return client.post("/accounts/ldap/", {"username": username, "password": password})


def lands_on(client: Client, response: object) -> str:
    """Follow the redirects after a response, and return the last redirect's URL."""
    return client.get(response.url, follow=True).redirect_chain[-1][0]


def current_code(device: TOTPDevice) -> str:
    return f"{TOTP(device.bin_key).token():06d}"


def signed_in_user(client: Client) -> User | None:
    user = client.get("/accounts/two-step/").wsgi_request.user
    return user if user.is_authenticated else None


def test_a_person_in_a_mapped_ldap_group_signs_in_with_its_permissions(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group
) -> None:
    response = sign_in(client)

    user = signed_in_user(client)
    assert response.status_code == 302
    assert user is not None
    assert user.email == "ana@example.org"
    assert CONTACT_WRITE in Crm(user).permissions()


@pytest.mark.parametrize("page", ["/", "/contacts/", "/contacts/new/", "/access/groups/"])
def test_an_ldap_account_without_two_step_sign_in_must_set_it_up_before_any_other_page(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group, page: str
) -> None:
    signed_in = sign_in(client)

    assert lands_on(client, signed_in) == "/accounts/two-step/"
    assert client.get(page).url == "/accounts/two-step/"


def test_an_ldap_account_reaches_pages_once_two_step_sign_in_is_on(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group
) -> None:
    sign_in(client)
    device = TOTPDevice.objects.devices_for_user(signed_in_user(client), confirmed=False).get()

    client.post("/accounts/two-step/", {"code": current_code(device)})

    assert client.get("/contacts/").status_code == 200


def test_an_ldap_account_with_two_step_sign_in_enters_a_code_after_the_password(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group
) -> None:
    sign_in(client)
    user = signed_in_user(client)
    device = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=True)
    client.logout()

    after_password = sign_in(client)
    signed_in_before_code = signed_in_user(client)
    after_code = client.post("/accounts/login/code/", {"code": current_code(device)})

    assert after_password.url == "/accounts/login/code/"
    assert signed_in_before_code is None
    assert after_code.status_code == 302
    assert client.get("/contacts/").status_code == 200


def test_an_oidc_account_is_not_made_to_set_up_two_step_sign_in(
    client: Client, mapped_group: Group
) -> None:
    oidc_identity = identity(issuer="https://idp.example.org", requires_two_step=False)
    user = sign_in_external(oidc_identity)
    client.force_login(user)

    assert client.get("/contacts/").status_code == 200


def test_a_wrong_password_signs_nobody_in_and_says_why(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group
) -> None:
    response = sign_in(client, password="a wrong guess")

    assert response.status_code == 403
    assert "That username or password is not right." in response.text
    assert signed_in_user(client) is None


def test_a_person_in_no_mapped_group_and_not_invited_cannot_sign_in(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group
) -> None:
    directory.identity = identity(directory_groups=frozenset({"cn=other,dc=example,dc=org"}))

    response = sign_in(client)

    assert response.status_code == 403
    assert "Ask an Admin to invite you." in response.text
    assert not User.objects.filter(email="ana@example.org").exists()


def test_an_invited_address_signs_in_through_ldap_without_a_mapped_group(
    client: Client, directory: FakeLdapDirectory, admin_crm: Crm
) -> None:
    admin_crm.invite("ana@example.org", lambda token: f"http://testserver/{token}")
    directory.identity = identity(directory_groups=frozenset())

    response = sign_in(client)

    assert lands_on(client, response) == "/accounts/two-step/"
    assert signed_in_user(client) is not None
    assert admin_crm.list_invitations() == []


def test_leaving_the_ldap_group_removes_the_group_membership_at_next_sign_in(
    client: Client, directory: FakeLdapDirectory, mapped_group: Group, admin_crm: Crm
) -> None:
    admin_crm.invite("ana@example.org", lambda token: f"http://testserver/{token}")
    sign_in(client)
    client.logout()
    directory.identity = identity(directory_groups=frozenset())

    sign_in(client)

    assert list(mapped_group.members.all()) == []


def test_the_sign_in_page_offers_the_configured_directory(
    client: Client, db: None, settings: object
) -> None:
    settings.LDAP = LDAP_SETTINGS

    page = client.get("/accounts/login/")

    assert "Sign in with Example Directory" in page.text
    assert 'href="/accounts/ldap/"' in page.text


def test_without_ldap_configured_the_page_does_not_exist(client: Client, db: None) -> None:
    assert client.get("/accounts/ldap/").status_code == 404
    assert "/accounts/ldap/" not in client.get("/accounts/login/").text
