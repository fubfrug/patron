"""Smoke tests: staff who may erase confirm an erasure on a page, and others can't reach it."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.core.models import Contact
from patron.core.plugin_handlers import register_erase_handler

pytestmark = pytest.mark.usefixtures("no_plugin_handlers")


@pytest.fixture
def maria(crm: Crm) -> Contact:
    contact = crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0101"}
    )
    crm.add_note(contact.id, "Gave at the spring gala.")
    return contact


@pytest.fixture
def admin_client(client: Client, admin_user: User) -> Client:
    client.force_login(admin_user)
    return client


def test_an_admin_confirms_and_erases_a_contact_from_its_page(
    admin_client: Client, maria: Contact
) -> None:
    contact_page = admin_client.get(f"/contacts/{maria.id}/").text
    confirm_page = admin_client.get(f"/contacts/{maria.id}/erase/").text

    erased = admin_client.post(f"/contacts/{maria.id}/erase/", follow=True)

    assert f'href="/contacts/{maria.id}/erase/"' in contact_page
    assert "cannot be undone" in confirm_page
    assert erased.redirect_chain == [(f"/contacts/{maria.id}/", 302)]
    assert "Gave at the spring gala." not in erased.text
    assert "817-555-0101" not in erased.text


def test_staff_without_the_erase_permission_see_no_link_and_are_refused(
    staff_client: Client, crm: Crm, maria: Contact
) -> None:
    contact_page = staff_client.get(f"/contacts/{maria.id}/").text

    response = staff_client.post(f"/contacts/{maria.id}/erase/")

    assert f"/contacts/{maria.id}/erase/" not in contact_page
    assert response.status_code == 403
    assert crm.get_contact(maria.id).fields["phone"] == "817-555-0101"


def test_a_failed_erasure_says_so_and_changes_nothing(
    admin_client: Client, admin_crm: Crm, maria: Contact
) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    def refuse(contact_id: int) -> None:
        raise RuntimeError("widgets could not erase its records")

    register_erase_handler("widgets", refuse)

    response = admin_client.post(f"/contacts/{maria.id}/erase/")

    assert response.status_code == 409
    assert "Erase failed" in response.text
    assert admin_crm.get_contact(maria.id).fields["phone"] == "817-555-0101"


def test_the_erase_page_requires_sign_in(client: Client, db: None) -> None:
    response = client.get("/contacts/1/erase/")

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")
