"""Smoke tests: staff manage tags and relationships from the Contact page."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.core.models import Contact
from patron.core.permissions import CONTACT_READ


@pytest.fixture
def maria(crm: Crm) -> Contact:
    return crm.create_contact({"kind": "person", "name": "Maria Ortega"})


def test_staff_add_and_remove_a_tag_on_the_contact_page(
    staff_client: Client, crm: Crm, maria: Contact
) -> None:
    added = staff_client.post(
        f"/contacts/{maria.id}/tags/add/", {"name": "Precinct chair"}, follow=True
    )

    assert "Precinct chair" in added.text
    assert crm.contact_tags(maria.id) == ["Precinct chair"]

    removed = staff_client.post(
        f"/contacts/{maria.id}/tags/remove/", {"name": "Precinct chair"}, follow=True
    )

    assert "Precinct chair" not in removed.text
    assert crm.contact_tags(maria.id) == []


def test_a_blank_tag_shows_an_error_on_the_contact_page(
    staff_client: Client, crm: Crm, maria: Contact
) -> None:
    response = staff_client.post(f"/contacts/{maria.id}/tags/add/", {"name": "  "})

    assert response.status_code == 200
    assert "This field is required." in response.text
    assert crm.contact_tags(maria.id) == []


def test_staff_find_and_link_a_contact_and_both_pages_show_it(
    staff_client: Client, crm: Crm, maria: Contact
) -> None:
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})

    choices = staff_client.get(f"/contacts/{maria.id}/relationships/new/", {"q": "labor"})
    staff_client.post(
        f"/contacts/{maria.id}/relationships/new/",
        {"kind": "employer", "related_contact_id": council.id},
    )

    assert "Tarrant Labor Council" in choices.text
    maria_page = staff_client.get(f"/contacts/{maria.id}/").text
    council_page = staff_client.get(f"/contacts/{council.id}/").text
    assert "Employer" in maria_page
    assert f'href="/contacts/{council.id}/"' in maria_page
    assert "Employee" in council_page
    assert f'href="/contacts/{maria.id}/"' in council_page


def test_the_relationship_search_leaves_out_the_contact_itself(
    staff_client: Client, maria: Contact
) -> None:
    choices = staff_client.get(f"/contacts/{maria.id}/relationships/new/", {"q": "Maria"})

    assert "No other Contacts match" in choices.text


def test_a_refused_relationship_shows_why(staff_client: Client, crm: Crm, maria: Contact) -> None:
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_relationship(maria.id, "spouse", luis.id)

    response = staff_client.post(
        f"/contacts/{maria.id}/relationships/new/",
        {"kind": "spouse", "related_contact_id": luis.id},
    )

    assert response.status_code == 200
    assert "These Contacts already have this relationship." in response.text


def test_staff_remove_a_relationship_from_the_contact_page(
    staff_client: Client, crm: Crm, maria: Contact
) -> None:
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    bob = crm.create_contact({"kind": "person", "name": "Bob Smith"})
    crm.add_relationship(maria.id, "spouse", luis.id)
    [link] = crm.contact_relationships(luis.id)

    wrong_contact = staff_client.post(
        f"/contacts/{bob.id}/relationships/{link.relationship_id}/remove/"
    )
    assert wrong_contact.status_code == 404
    assert len(crm.contact_relationships(maria.id)) == 1

    staff_client.post(f"/contacts/{luis.id}/relationships/{link.relationship_id}/remove/")

    assert crm.contact_relationships(maria.id) == []


def test_the_contact_page_fits_a_phone(staff_client: Client, maria: Contact) -> None:
    page = staff_client.get(f"/contacts/{maria.id}/").text

    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in page


@pytest.mark.parametrize(
    "path", ["tags/add/", "tags/remove/", "relationships/new/", "relationships/1/remove/"]
)
def test_tag_and_relationship_pages_require_sign_in(client: Client, db: None, path: str) -> None:
    response = client.post(f"/contacts/1/{path}")

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


@pytest.mark.parametrize("path", ["tags/add/", "tags/remove/", "relationships/1/remove/"])
def test_tag_and_relationship_changes_only_accept_post(
    staff_client: Client, maria: Contact, path: str
) -> None:
    assert staff_client.get(f"/contacts/{maria.id}/{path}").status_code == 405


def test_a_reader_sees_tags_and_relationships_but_cannot_change_them(
    client: Client, admin_crm: Crm, crm: Crm, maria: Contact
) -> None:
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_tag(maria.id, "Donor")
    crm.add_relationship(maria.id, "spouse", luis.id)
    reader_role = admin_crm.create_role("Reader", [CONTACT_READ])
    reader = User.objects.create_user(username="reader")
    admin_crm.create_group("Readers", role_ids=[reader_role.id], member_ids=[reader.id])
    client.force_login(reader)

    page = client.get(f"/contacts/{maria.id}/")
    refused = client.post(f"/contacts/{maria.id}/tags/add/", {"name": "Volunteer"})

    assert "Donor" in page.text
    assert "Luis Ortega" in page.text
    assert refused.status_code == 403
    assert crm.contact_tags(maria.id) == ["Donor"]
