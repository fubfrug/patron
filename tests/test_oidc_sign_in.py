"""OIDC sign-in through the pages, with a fake OIDC adapter in place of a real provider."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from patron.core import invitations, oidc_pages
from patron.core.crm import Crm
from patron.core.external_identity import ExternalIdentity
from patron.core.models import AuditEntry, Group
from patron.core.oidc_settings import OidcSettings
from patron.core.permissions import CONTACT_WRITE

ISSUER = "https://idp.example.org"
FAKE_AUTHORIZE_URL = f"{ISSUER}/authorize"


@dataclass
class FakeOidcProvider:
    """Hands back the identity a test chose, for the nonce the sign-in page sent."""

    identity: ExternalIdentity
    name: str = "Example"

    def authorization_url(
        self, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str:
        self.sent_nonce = nonce
        return f"{FAKE_AUTHORIZE_URL}?state={state}"

    def identity_for(
        self, code: str, redirect_uri: str, nonce: str, code_verifier: str
    ) -> ExternalIdentity:
        assert nonce == self.sent_nonce
        return self.identity


def identity(email: str = "ana@example.org", **changes: object) -> ExternalIdentity:
    base = ExternalIdentity(
        issuer=ISSUER,
        subject=f"subject-of-{email}",
        email=email,
        email_verified=True,
        directory_groups=frozenset(),
        mfa=False,
    )
    return replace(base, **changes)


OIDC_SETTINGS = OidcSettings(
    name="Example", issuer=ISSUER, client_id="patron-client", client_secret="client-secret"
)


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch, settings: object) -> FakeOidcProvider:
    settings.OIDC = OIDC_SETTINGS
    fake = FakeOidcProvider(identity())
    monkeypatch.setattr(oidc_pages, "configured_provider", lambda: fake)
    return fake


def sign_in(client: Client, provider: FakeOidcProvider, signing_in: ExternalIdentity) -> object:
    """Follow the sign-in from Patron to the provider and back, and return the last response."""
    provider.identity = signing_in
    started = client.get("/accounts/oidc/start/")
    [state] = parse_qs(urlsplit(started.url).query)["state"]
    return client.get("/accounts/oidc/callback/", {"code": "a-code", "state": state})


def signed_in_user(client: Client) -> User | None:
    user = client.get("/").wsgi_request.user
    return user if user.is_authenticated else None


def test_an_uninvited_address_with_no_mapped_group_cannot_sign_in(
    client: Client, provider: FakeOidcProvider, db: None
) -> None:
    response = sign_in(client, provider, identity("stranger@gmail.com"))

    assert response.status_code == 403
    assert "Ask an Admin to invite you." in response.text
    assert "Permissions through the Groups" not in response.text
    assert signed_in_user(client) is None
    assert not User.objects.filter(email="stranger@gmail.com").exists()


@pytest.fixture
def mapped_group(admin_crm: Crm) -> Group:
    """The Group "Staff", which holds the Staff preset and maps the directory group "staff"."""
    [staff_preset] = [role for role in admin_crm.list_roles() if role.name == "Staff"]
    return admin_crm.create_group(
        "Staff", role_ids=[staff_preset.id], member_ids=[], directory_groups=["staff"]
    )


def test_a_mapped_directory_group_admits_the_person_with_its_permissions(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    response = sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))

    user = signed_in_user(client)
    assert response.status_code == 302
    assert user is not None
    assert user.email == "ana@example.org"
    assert CONTACT_WRITE in Crm(user).permissions()


def test_leaving_the_directory_group_removes_the_group_membership_at_next_sign_in(
    client: Client, provider: FakeOidcProvider, mapped_group: Group, admin_crm: Crm
) -> None:
    other_group = admin_crm.create_group(
        "Volunteers", role_ids=[], member_ids=[], directory_groups=["volunteers"]
    )
    sign_in(client, provider, identity(directory_groups=frozenset({"staff", "volunteers"})))
    client.logout()

    sign_in(client, provider, identity(directory_groups=frozenset({"volunteers"})))

    user = signed_in_user(client)
    assert user is not None
    assert CONTACT_WRITE not in Crm(user).permissions()
    assert list(mapped_group.members.all()) == []
    assert list(other_group.members.all()) == [user]


def test_leaving_every_mapped_group_refuses_a_person_admitted_only_by_groups(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))
    client.logout()

    response = sign_in(client, provider, identity(directory_groups=frozenset()))

    assert response.status_code == 403
    assert signed_in_user(client) is None
    assert list(mapped_group.members.all()) == []


def test_a_group_without_directory_groups_keeps_its_members(
    client: Client, provider: FakeOidcProvider, mapped_group: Group, admin_crm: Crm
) -> None:
    sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))
    user = signed_in_user(client)
    hand_managed = admin_crm.create_group("Board", role_ids=[], member_ids=[user.id])
    client.logout()

    sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))

    assert list(hand_managed.members.all()) == [user]


def test_directory_membership_changes_are_audited_as_the_directory(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    before = AuditEntry.objects.latest("sequence").sequence
    sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))
    client.logout()
    sign_in(client, provider, identity(directory_groups=frozenset()))

    entries = AuditEntry.objects.filter(table_name="group_members", sequence__gt=before).order_by(
        "sequence"
    )
    assert [(entry.event_type, entry.actor) for entry in entries] == [
        ("group_member.created", "system:directory"),
        ("group_member.deleted", "system:directory"),
    ]


def invite(admin_crm: Crm, email: str) -> None:
    admin_crm.invite(email, lambda token: f"http://testserver/{token}")


def test_an_invited_address_signs_in_and_uses_up_the_invitation(
    client: Client, provider: FakeOidcProvider, admin_crm: Crm
) -> None:
    invite(admin_crm, "ana@example.org")

    response = sign_in(client, provider, identity("Ana@Example.org"))

    user = signed_in_user(client)
    assert response.status_code == 302
    assert user is not None
    assert user.username == "ana@example.org"
    assert admin_crm.list_invitations() == []


def test_an_invited_person_keeps_access_with_no_mapped_group(
    client: Client, provider: FakeOidcProvider, admin_crm: Crm
) -> None:
    invite(admin_crm, "ana@example.org")
    sign_in(client, provider, identity())
    client.logout()

    response = sign_in(client, provider, identity())

    assert response.status_code == 302
    assert signed_in_user(client) is not None


def test_an_unverified_address_does_not_match_an_invitation(
    client: Client, provider: FakeOidcProvider, admin_crm: Crm
) -> None:
    invite(admin_crm, "ana@example.org")

    response = sign_in(client, provider, identity(email_verified=False))

    assert response.status_code == 403
    assert signed_in_user(client) is None


def test_an_expired_invitation_does_not_admit(
    client: Client, provider: FakeOidcProvider, admin_crm: Crm, monkeypatch: pytest.MonkeyPatch
) -> None:
    invite(admin_crm, "ana@example.org")
    monkeypatch.setattr(invitations, "INVITATION_LIFETIME", timedelta(0))

    response = sign_in(client, provider, identity())

    assert response.status_code == 403


def test_an_address_with_a_local_account_cannot_take_it_over(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    User.objects.create_user(username="ana@example.org", password="correct horse battery")

    response = sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))

    assert response.status_code == 403
    assert signed_in_user(client) is None


def test_with_the_mfa_setting_on_a_sign_in_without_the_mfa_claim_fails(
    client: Client, provider: FakeOidcProvider, mapped_group: Group, settings: object
) -> None:
    settings.OIDC = replace(OIDC_SETTINGS, require_mfa=True)

    response = sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))

    assert response.status_code == 403
    assert signed_in_user(client) is None
    assert list(mapped_group.members.all()) == []


def test_with_the_mfa_setting_on_a_sign_in_with_the_mfa_claim_succeeds(
    client: Client, provider: FakeOidcProvider, mapped_group: Group, settings: object
) -> None:
    settings.OIDC = replace(OIDC_SETTINGS, require_mfa=True)

    signing_in = identity(directory_groups=frozenset({"staff"}), mfa=True)
    response = sign_in(client, provider, signing_in)

    assert response.status_code == 302
    assert signed_in_user(client) is not None


def test_a_callback_with_the_wrong_state_signs_nobody_in(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    provider.identity = identity(directory_groups=frozenset({"staff"}))
    client.get("/accounts/oidc/start/")

    response = client.get("/accounts/oidc/callback/", {"code": "a-code", "state": "forged"})

    assert response.status_code == 403
    assert signed_in_user(client) is None


def test_a_callback_that_never_started_here_signs_nobody_in(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    response = client.get("/accounts/oidc/callback/", {"code": "a-code", "state": "any"})

    assert response.status_code == 403


def test_a_provider_error_signs_nobody_in(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    provider.identity = identity(directory_groups=frozenset({"staff"}))
    started = client.get("/accounts/oidc/start/")
    [state] = parse_qs(urlsplit(started.url).query)["state"]

    response = client.get("/accounts/oidc/callback/", {"error": "access_denied", "state": state})

    assert response.status_code == 403
    assert signed_in_user(client) is None


def test_without_oidc_configured_the_pages_do_not_exist(client: Client, db: None) -> None:
    assert client.get("/accounts/oidc/start/").status_code == 404


def test_the_sign_in_page_offers_the_configured_provider(
    client: Client, db: None, settings: object
) -> None:
    settings.OIDC = replace(OIDC_SETTINGS, name="Google")

    page = client.get("/accounts/login/", {"next": "/contacts/new/"})

    assert "Sign in with Google" in page.text
    assert 'href="/accounts/oidc/start/"' in page.text


def test_without_oidc_the_sign_in_page_offers_only_a_password(client: Client, db: None) -> None:
    assert "Sign in with" not in client.get("/accounts/login/").text


def test_a_person_with_two_step_sign_in_enters_a_code_after_the_provider(
    client: Client, provider: FakeOidcProvider, mapped_group: Group
) -> None:
    sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))
    user = signed_in_user(client)
    device = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=True)
    client.logout()

    after_provider = sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))
    signed_in_before_code = signed_in_user(client)
    code = f"{TOTP(device.bin_key).token():06d}"
    after_code = client.post("/accounts/login/code/", {"code": code})

    assert after_provider.url == "/accounts/login/code/"
    assert signed_in_before_code is None
    assert after_code.status_code == 302
    assert client.get("/").status_code == 200
    assert signed_in_user(client) == user


def test_an_invited_person_in_a_mapped_group_keeps_access_after_leaving_it(
    client: Client, provider: FakeOidcProvider, mapped_group: Group, admin_crm: Crm
) -> None:
    invite(admin_crm, "ana@example.org")
    sign_in(client, provider, identity(directory_groups=frozenset({"staff"})))
    client.logout()

    response = sign_in(client, provider, identity(directory_groups=frozenset()))

    assert response.status_code == 302
    assert signed_in_user(client) is not None
    assert admin_crm.list_invitations() == []
