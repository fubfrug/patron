"""Two-step sign-in: a user turns on TOTP, and then a code is part of every sign-in."""

from __future__ import annotations

import re
from base64 import b32decode, b32encode

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from patron.core.crm import Crm
from patron.core.two_step_pages import CodeForm, confirmed_device, verify_code

PASSWORD = "correct horse battery"


def code_for(base32_key: str) -> str:
    return f"{TOTP(b32decode(base32_key)).token():06d}"


def key_on_setup_page(page_text: str) -> str:
    [key] = re.findall(r'<code id="two-step-key">([A-Z2-7]+)</code>', page_text)
    return key


def sign_in_with_password(client: Client, username: str) -> object:
    return client.post("/accounts/login/", {"username": username, "password": PASSWORD})


@pytest.fixture
def volunteer(db: None) -> User:
    return User.objects.create_user(username="volunteer", password=PASSWORD)


@pytest.fixture
def volunteer_key(volunteer: User) -> str:
    """Give the volunteer a confirmed TOTP device that has never been used, and return its key."""
    device = TOTPDevice.objects.create(user=volunteer, name="Authenticator app", confirmed=True)
    return b32encode(device.bin_key).decode()


def test_a_user_turns_on_two_step_sign_in(client: Client, volunteer: User) -> None:
    client.force_login(volunteer)

    setup = client.get("/accounts/two-step/")
    key = key_on_setup_page(setup.text)
    confirmed = client.post("/accounts/two-step/", {"code": code_for(key)}, follow=True)

    assert "Two-step sign-in is on" in confirmed.text


def test_a_wrong_code_does_not_turn_on_two_step_sign_in(client: Client, volunteer: User) -> None:
    client.force_login(volunteer)
    client.get("/accounts/two-step/")

    response = client.post("/accounts/two-step/", {"code": "000000"})
    client.logout()
    signed_in = sign_in_with_password(client, "volunteer")

    assert "not right" in response.text
    assert signed_in.url == "/"


def test_a_password_alone_does_not_sign_in_a_user_with_two_step(
    client: Client, volunteer_key: str
) -> None:
    response = sign_in_with_password(client, "volunteer")
    home = client.get("/")

    assert response.url == "/accounts/login/code/"
    assert not home.wsgi_request.user.is_authenticated


def test_the_password_and_a_code_sign_in_a_user_with_two_step(
    client: Client, volunteer_key: str
) -> None:
    sign_in_with_password(client, "volunteer")

    response = client.post("/accounts/login/code/", {"code": code_for(volunteer_key)})
    home = client.get("/")

    assert response.url == "/"
    assert home.wsgi_request.user.username == "volunteer"


def test_a_wrong_code_does_not_sign_in(client: Client, volunteer_key: str) -> None:
    sign_in_with_password(client, "volunteer")

    response = client.post("/accounts/login/code/", {"code": "000000"})
    home = client.get("/")

    assert response.status_code == 200
    assert "not right" in response.text
    assert not home.wsgi_request.user.is_authenticated


def test_a_code_works_only_once(client: Client, volunteer_key: str) -> None:
    code = code_for(volunteer_key)
    sign_in_with_password(client, "volunteer")
    client.post("/accounts/login/code/", {"code": code})
    client.logout()

    sign_in_with_password(client, "volunteer")
    replayed = client.post("/accounts/login/code/", {"code": code})

    assert replayed.status_code == 200
    assert not client.get("/").wsgi_request.user.is_authenticated


def test_the_code_page_without_a_password_goes_back_to_sign_in(client: Client, db: None) -> None:
    response = client.post("/accounts/login/code/", {"code": "123456"})

    assert response.url == "/accounts/login/"


def test_the_code_step_keeps_a_safe_next_page(client: Client, volunteer_key: str) -> None:
    client.post(
        "/accounts/login/?next=/access/roles/", {"username": "volunteer", "password": PASSWORD}
    )

    response = client.post("/accounts/login/code/", {"code": code_for(volunteer_key)})

    assert response.url == "/access/roles/"


@pytest.fixture
def two_step_role_member(admin_crm: Crm, volunteer: User) -> User:
    """Put the volunteer in a Group whose Role requires two-step sign-in."""
    role = admin_crm.create_role("Comptroller", ["core:contact.read"], requires_two_step=True)
    admin_crm.create_group("Finance", role_ids=[role.id], member_ids=[volunteer.id])
    return volunteer


def test_an_admin_requires_two_step_sign_in_for_a_role(client: Client, admin_user: User) -> None:
    client.force_login(admin_user)
    form = {"name": "Comptroller", "permissions": ["core:contact.read"], "requires_two_step": "on"}

    created = client.post("/access/roles/new/", form)
    role_page = client.get(created.url)

    [role] = [role for role in Crm(admin_user).list_roles() if role.name == "Comptroller"]
    assert role.requires_two_step
    assert "requires two-step sign-in" in role_page.text


def test_a_clone_keeps_the_two_step_requirement(admin_crm: Crm) -> None:
    role = admin_crm.create_role("Comptroller", [], requires_two_step=True)

    clone = admin_crm.clone_role(role.id, "Deputy comptroller")

    assert clone.requires_two_step


def test_a_role_that_requires_two_step_sends_its_holder_to_set_it_up(
    client: Client, two_step_role_member: User
) -> None:
    sign_in_with_password(client, "volunteer")

    pages = [client.get(path) for path in ["/", "/contacts/1/", "/access/roles/"]]
    setup = client.get("/accounts/two-step/")

    assert {page.url for page in pages} == {"/accounts/two-step/"}
    assert "requires two-step sign-in" in setup.text


def test_after_setting_up_two_step_the_holder_reaches_other_pages(
    client: Client, two_step_role_member: User
) -> None:
    sign_in_with_password(client, "volunteer")
    key = key_on_setup_page(client.get("/accounts/two-step/").text)

    client.post("/accounts/two-step/", {"code": code_for(key)})
    home = client.get("/")

    assert home.status_code == 200


def test_a_holder_who_must_set_up_two_step_can_still_sign_out(
    client: Client, two_step_role_member: User
) -> None:
    sign_in_with_password(client, "volunteer")

    client.post("/accounts/logout/")

    assert not client.get("/").wsgi_request.user.is_authenticated


def test_a_session_without_the_code_step_is_signed_out(
    client: Client, volunteer: User, volunteer_key: str
) -> None:
    client.force_login(volunteer)

    response = client.get("/")

    assert response.url.startswith("/accounts/login/")
    assert not client.get("/").wsgi_request.user.is_authenticated


def test_two_requests_with_one_code_sign_in_only_once(volunteer: User, volunteer_key: str) -> None:
    """Both requests load the device before either checks the code, as overlapping requests do."""
    first_request_device = confirmed_device(volunteer)
    second_request_device = confirmed_device(volunteer)
    code = code_for(volunteer_key)

    first = verify_code(CodeForm({"code": code}), first_request_device)
    second = verify_code(CodeForm({"code": code}), second_request_device)

    assert first is not None
    assert second is None


def test_a_password_change_between_the_steps_cancels_the_sign_in(
    client: Client, volunteer: User, volunteer_key: str
) -> None:
    sign_in_with_password(client, "volunteer")
    volunteer.set_password("a new password after a leak")
    volunteer.save()

    response = client.post("/accounts/login/code/", {"code": code_for(volunteer_key)})

    assert response.url == "/accounts/login/"
    assert not client.get("/").wsgi_request.user.is_authenticated
