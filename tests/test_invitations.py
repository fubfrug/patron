"""Local accounts by invitation: only an invited address can create an account."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import Client

from patron.core import invitations
from patron.core.crm import Crm
from patron.core.models import AuditEntry
from patron.core.permissions import PermissionDeniedError

NEW_PASSWORD = "a long and unusual passphrase"


def invitation_link(message: mail.EmailMessage) -> str:
    [link] = re.findall(r"http://testserver(/\S+)", message.body)
    return link


def invite(client: Client, admin_user: User, email: str) -> str:
    """Invite `email` as the Admin, sign out, and return the path in the invitation email."""
    client.force_login(admin_user)
    client.post("/access/invitations/", {"email": email})
    client.logout()
    return invitation_link(mail.outbox[-1])


def accept(client: Client, link: str) -> object:
    form = {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}
    return client.post(link, form)


def test_the_invitation_email_goes_through_the_in_memory_backend(settings: object) -> None:
    assert settings.EMAIL_BACKEND == "django.core.mail.backends.locmem.EmailBackend"


def test_an_invited_person_creates_a_local_account_and_signs_in(
    client: Client, admin_user: User
) -> None:
    link = invite(client, admin_user, "Volunteer@Example.org")

    [message] = mail.outbox
    accepted = accept(client, link)
    client.logout()
    signed_in = client.post(
        "/accounts/login/", {"username": "volunteer@example.org", "password": NEW_PASSWORD}
    )

    assert message.to == ["volunteer@example.org"]
    assert accepted.status_code == 302
    assert signed_in.status_code == 302
    assert signed_in.url == "/"
    assert User.objects.get(username="volunteer@example.org").email == "volunteer@example.org"


def test_an_invitation_link_works_only_once(client: Client, admin_user: User) -> None:
    link = invite(client, admin_user, "volunteer@example.org")
    accept(client, link)
    client.logout()

    second = accept(client, link)

    assert second.status_code == 404
    assert User.objects.filter(username="volunteer@example.org").count() == 1


def test_a_made_up_link_creates_no_account(client: Client, db: None) -> None:
    response = accept(client, "/accounts/invitation/not-a-real-token/")

    assert response.status_code == 404
    assert not User.objects.exists()


def test_an_expired_invitation_creates_no_account(
    client: Client, admin_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = invite(client, admin_user, "volunteer@example.org")
    monkeypatch.setattr(invitations, "INVITATION_LIFETIME", timedelta(0))

    response = accept(client, link)

    assert response.status_code == 404
    assert not User.objects.filter(username="volunteer@example.org").exists()


def test_inviting_again_replaces_the_old_link(client: Client, admin_user: User) -> None:
    old_link = invite(client, admin_user, "volunteer@example.org")
    new_link = invite(client, admin_user, "volunteer@example.org")

    assert accept(client, old_link).status_code == 404
    assert accept(client, new_link).status_code == 302


def test_a_weak_password_is_refused(client: Client, admin_user: User) -> None:
    link = invite(client, admin_user, "volunteer@example.org")

    response = client.post(link, {"new_password1": "password", "new_password2": "password"})

    assert response.status_code == 200
    assert "too common" in response.text
    assert not User.objects.filter(username="volunteer@example.org").exists()


def test_an_address_that_already_has_an_account_is_not_invited(
    admin_crm: Crm, admin_user: User
) -> None:
    User.objects.create_user(username="maria@example.org", email="maria@example.org")

    with pytest.raises(ValidationError, match="already has an account"):
        admin_crm.invite("maria@example.org", link_for=lambda token: token)

    assert mail.outbox == []


def test_only_a_holder_of_access_manage_can_invite(
    client: Client, crm: Crm, staff_user: User
) -> None:
    client.force_login(staff_user)

    with pytest.raises(PermissionDeniedError):
        crm.invite("someone@example.org", link_for=lambda token: token)
    response = client.post("/access/invitations/", {"email": "someone@example.org"})

    assert response.status_code == 403
    assert mail.outbox == []


def test_the_invitations_page_lists_open_invitations(client: Client, admin_user: User) -> None:
    invite(client, admin_user, "volunteer@example.org")
    client.force_login(admin_user)

    response = client.get("/access/invitations/")

    assert "volunteer@example.org" in response.text


def test_inviting_is_in_the_audit_trail(admin_crm: Crm) -> None:
    admin_crm.invite("volunteer@example.org", link_for=lambda token: token)

    entry = AuditEntry.objects.get(event_type="invitation.created")
    assert entry.actor.startswith("user:")
    assert entry.changes["email"]["new"] == "volunteer@example.org"


def test_an_address_too_long_for_a_username_is_not_invited(admin_crm: Crm) -> None:
    too_long = "a" * 64 + "@" + "b" * 60 + "." + "c" * 30 + ".org"

    with pytest.raises(ValidationError, match="too long"):
        admin_crm.invite(too_long, link_for=lambda token: token)

    assert mail.outbox == []


def test_the_longest_address_that_fits_a_username_creates_an_account(
    client: Client, admin_user: User
) -> None:
    longest = "a" * 64 + "@" + "b" * 60 + "." + "c" * 20 + ".org"
    assert len(longest) == 150

    response = accept(client, invite(client, admin_user, longest))

    assert response.status_code == 302
    assert User.objects.filter(username=longest).exists()
