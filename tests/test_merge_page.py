"""Smoke tests: staff pick a duplicate on a page and merge it into the Contact they keep."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.test import Client

from patron.core import contact_merge
from patron.core.contact_merge import register_merge_handler
from patron.core.crm import Crm
from patron.core.models import Contact


@pytest.fixture(autouse=True)
def no_registered_handlers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(contact_merge, "_merge_handlers", {})
    yield


@pytest.fixture
def maria(crm: Crm) -> Contact:
    return crm.create_contact({"kind": "person", "name": "Maria Ortega"})


@pytest.fixture
def duplicate(crm: Crm) -> Contact:
    return crm.create_contact({"kind": "person", "name": "María Ortega"})


def test_staff_find_a_duplicate_and_merge_it_from_the_contact_page(
    staff_client: Client, crm: Crm, maria: Contact, duplicate: Contact
) -> None:
    crm.add_note(duplicate.id, "Gave at the spring gala.")
    contact_page = staff_client.get(f"/contacts/{maria.id}/").text
    choices = staff_client.get(f"/contacts/{maria.id}/merge/", {"q": "Ortega"})

    merged = staff_client.post(
        f"/contacts/{maria.id}/merge/", {"absorbed_contact_id": duplicate.id}, follow=True
    )

    assert f'href="/contacts/{maria.id}/merge/"' in contact_page
    assert "María Ortega" in choices.text
    assert merged.redirect_chain == [(f"/contacts/{maria.id}/", 302)]
    assert "Gave at the spring gala." in merged.text


def test_the_merge_search_leaves_out_the_contact_itself(
    staff_client: Client, maria: Contact
) -> None:
    choices = staff_client.get(f"/contacts/{maria.id}/merge/", {"q": "Maria Ortega"})

    assert "No other Contacts match" in choices.text


def test_the_absorbed_contacts_page_leads_to_the_kept_contact(
    staff_client: Client, crm: Crm, maria: Contact, duplicate: Contact
) -> None:
    crm.merge_contacts(maria.id, duplicate.id)

    response = staff_client.get(f"/contacts/{duplicate.id}/")

    assert response.status_code == 302
    assert response.url == f"/contacts/{maria.id}/"


def test_a_failed_merge_says_so_and_changes_nothing(
    staff_client: Client, admin_crm: Crm, crm: Crm, maria: Contact, duplicate: Contact
) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    def refuse(kept_id: int, absorbed_id: int) -> None:
        raise RuntimeError("widgets could not move its records")

    register_merge_handler("widgets", refuse)

    response = staff_client.post(
        f"/contacts/{maria.id}/merge/", {"absorbed_contact_id": duplicate.id}
    )

    assert response.status_code == 409
    assert "Merge failed" in response.text
    assert crm.get_contact(duplicate.id).id == duplicate.id


def test_the_merge_page_requires_sign_in(client: Client, db: None) -> None:
    response = client.get("/contacts/1/merge/")

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")
