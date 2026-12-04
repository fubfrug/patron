"""Smoke tests: staff create, view, and edit Contacts through the server-rendered pages."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils.dateformat import format as date_format

from patron.core.crm import Crm

PERSON_FORM = {
    "kind": "person",
    "name": "Maria Ortega",
    "preferred_name": "Mari",
    "form_of_address": "Judge Ortega",
    "email": "maria@example.org",
    "phone": "817-555-0100",
    "street_address": "100 Main St",
    "city": "Fort Worth",
    "state": "TX",
    "postal_code": "76102",
    "preferred_contact_method": "phone",
    "do_not_contact": "on",
}


@pytest.fixture
def staff_client(client: Client, staff_user: User) -> Client:
    client.force_login(staff_user)
    return client


def test_staff_create_a_person_contact_and_see_it(staff_client: Client) -> None:
    created = staff_client.post("/contacts/new/", PERSON_FORM, follow=True)

    assert created.status_code == 200
    assert "Judge Ortega" in created.text
    assert "maria@example.org" in created.text
    assert "Do not contact" in created.text


def test_staff_create_an_organization_contact(staff_client: Client) -> None:
    form = {"kind": "organization", "name": "Tarrant Labor Council"}

    created = staff_client.post("/contacts/new/", form, follow=True)

    assert created.status_code == 200
    assert "Tarrant Labor Council" in created.text
    assert "Organization" in created.text


def test_staff_edit_a_contact_and_the_edit_is_audited_as_them(
    staff_client: Client, crm: Crm, staff_user: User
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    edit_form = staff_client.get(f"/contacts/{contact.id}/edit/")
    edited = staff_client.post(
        f"/contacts/{contact.id}/edit/",
        {"kind": "person", "name": "Bob Smith", "form_of_address": "Commissioner Smith"},
        follow=True,
    )

    assert 'value="Bob Smith"' in edit_form.text
    assert "Commissioner Smith" in edited.text
    update = crm.contact_history(contact.id)[-1]
    assert update.actor == f"user:{staff_user.pk}"
    assert update.changes == {"form_of_address": {"old": "", "new": "Commissioner Smith"}}


def test_an_invalid_form_shows_the_error(staff_client: Client) -> None:
    response = staff_client.post("/contacts/new/", {**PERSON_FORM, "email": "not an email"})

    assert response.status_code == 200
    assert "Enter a valid email address." in response.text


def test_a_missing_contact_is_a_404(staff_client: Client) -> None:
    assert staff_client.get("/contacts/999999/").status_code == 404
    assert staff_client.get("/contacts/999999/edit/").status_code == 404


@pytest.mark.parametrize(
    "path", ["/contacts/new/", "/contacts/1/", "/contacts/1/edit/", "/contacts/1/notes/"]
)
def test_contact_pages_require_sign_in(client: Client, db: None, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_staff_add_a_note_and_see_its_author_and_date(
    staff_client: Client, crm: Crm, staff_user: User
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    added = staff_client.post(
        f"/contacts/{contact.id}/notes/", {"text": "Loves talking about manatees"}, follow=True
    )

    [note] = crm.get_contact(contact.id).notes
    assert added.status_code == 200
    assert "Loves talking about manatees" in added.text
    assert staff_user.username in added.text
    assert date_format(note.written_at, "M j, Y") in added.text


def test_an_empty_note_shows_the_error(staff_client: Client, crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    response = staff_client.post(f"/contacts/{contact.id}/notes/", {"text": ""})

    assert response.status_code == 200
    assert "This field is required." in response.text
    assert crm.get_contact(contact.id).notes == ()


@pytest.fixture
def volunteer_client(client: Client, admin_crm: Crm) -> Client:
    """A client signed in as a user who can read and write Contacts, but not Sensitive data."""
    volunteer = User.objects.create_user(username="volunteer")
    role = admin_crm.create_role("Volunteer", ["core:contact.read", "core:contact.write"])
    admin_crm.create_group("Volunteers", role_ids=[role.id], member_ids=[volunteer.id])
    client.force_login(volunteer)
    return client


def test_the_contact_page_leaves_out_sensitive_notes_and_fields_entirely(
    volunteer_client: Client, admin_crm: Crm, crm: Crm
) -> None:
    contact = crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0142"}
    )
    crm.add_note(contact.id, "Loves talking about manatees")
    crm.add_note(contact.id, "Avoid mentioning her ex-spouse", sensitive=True)
    admin_crm.set_field_sensitive("phone", sensitive=True)

    page = volunteer_client.get(f"/contacts/{contact.id}/").text
    edit_form = volunteer_client.get(f"/contacts/{contact.id}/edit/").text
    new_form = volunteer_client.get("/contacts/new/").text

    assert "Loves talking about manatees" in page
    assert "ex-spouse" not in page
    assert "Sensitive" not in page
    assert "Phone" not in page
    assert "817-555-0142" not in page
    assert 'name="phone"' not in edit_form
    assert "817-555-0142" not in edit_form
    assert 'name="phone"' not in new_form


def test_staff_see_and_add_sensitive_notes_on_the_contact_page(
    staff_client: Client, crm: Crm
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    added = staff_client.post(
        f"/contacts/{contact.id}/notes/",
        {"text": "Avoid mentioning her ex-spouse", "sensitive": "on"},
        follow=True,
    )

    [note] = crm.get_contact(contact.id).notes
    assert note.is_sensitive is True
    assert "Avoid mentioning her ex-spouse" in added.text
