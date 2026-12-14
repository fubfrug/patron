"""Smoke tests: the Contact page follows the Admin's layout and leaves out Sensitive fields."""

from __future__ import annotations

import re

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm

MARIA = {
    "kind": "person",
    "name": "Maria Ortega",
    "form_of_address": "Judge Ortega",
    "phone": "817-555-0142",
    "email": "maria@example.org",
    "precinct": "1043",
}


@pytest.fixture
def arranged_maria(admin_crm: Crm, crm: Crm) -> int:
    """Maria, with a person layout in an order that differs from the core field order."""
    admin_crm.add_custom_field("precinct", "Precinct")
    admin_crm.set_contact_layout(
        "person",
        [
            ("Before you talk", ("notes", "form_of_address")),
            ("Reach her", ("phone", "precinct", "email")),
        ],
    )
    contact = crm.create_contact(MARIA)
    crm.add_note(contact.id, "Loves talking about manatees")
    return contact.id


def _in_page_order(page: str, *texts: str) -> bool:
    positions = [page.index(text) for text in texts]
    return positions == sorted(positions)


def test_the_contact_page_renders_in_the_admins_order(
    client: Client, staff_user: User, arranged_maria: int
) -> None:
    client.force_login(staff_user)

    page = client.get(f"/contacts/{arranged_maria}/").text
    # The list pane before the record also names Maria, so look from the inspector on.
    inspector = page[page.index('<aside class="inspector"') :]

    assert _in_page_order(
        inspector,
        "Before you talk",
        "Loves talking about manatees",
        "Judge Ortega",
        "Reach her",
        "817-555-0142",
        "1043",
        "maria@example.org",
    )
    assert 'href="tel:817-555-0142"' in page
    assert 'href="mailto:maria@example.org"' in page


def test_the_contact_page_leaves_out_a_field_the_layout_does_not_place(
    client: Client, staff_user: User, arranged_maria: int
) -> None:
    client.force_login(staff_user)

    page = client.get(f"/contacts/{arranged_maria}/").text

    assert "Person" not in page.split("<h1>")[1]


def test_organizations_follow_their_own_layout(
    client: Client, staff_user: User, admin_crm: Crm, crm: Crm, arranged_maria: int
) -> None:
    contact = crm.create_contact(
        {"kind": "organization", "name": "Tarrant Labor Council", "phone": "817-555-0100"}
    )
    client.force_login(staff_user)

    page = client.get(f"/contacts/{contact.id}/").text

    assert "Reach her" not in page
    assert "Details" in page
    assert "817-555-0100" in page


def test_the_layout_hides_a_sensitive_custom_field_and_its_empty_section(
    client: Client, volunteer_user: User, admin_crm: Crm, arranged_maria: int
) -> None:
    admin_crm.set_field_sensitive("precinct", sensitive=True)
    admin_crm.set_field_sensitive("phone", sensitive=True)
    admin_crm.set_field_sensitive("email", sensitive=True)
    client.force_login(volunteer_user)

    page = client.get(f"/contacts/{arranged_maria}/").text

    assert "Maria Ortega" in page
    assert "Judge Ortega" in page
    assert "1043" not in page
    assert "Precinct" not in page
    assert "817-555-0142" not in page
    assert "Reach her" not in page
    assert not re.search(r"<dd>\s*</dd>", page)


def test_staff_fill_in_a_custom_field_on_the_new_and_edit_forms(
    client: Client, staff_user: User, admin_crm: Crm, crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    admin_crm.set_contact_layout("person", [("Reach her", ("precinct",))])
    client.force_login(staff_user)

    created = client.post(
        "/contacts/new/", {"kind": "person", "name": "Maria Ortega", "precinct": "1043"}
    )
    contact_id = int(created.url.strip("/").split("/")[-1])
    edit_form = client.get(f"/contacts/{contact_id}/edit/").text
    client.post(
        f"/contacts/{contact_id}/edit/",
        {"kind": "person", "name": "Maria Ortega", "precinct": "2001"},
    )

    assert 'value="1043"' in edit_form
    assert "Precinct" in edit_form
    assert crm.get_contact(contact_id).fields["precinct"] == "2001"
    assert "2001" in client.get(f"/contacts/{contact_id}/").text


def test_a_sensitive_custom_field_is_left_off_the_forms_of_a_reader_without_the_permission(
    client: Client, volunteer_user: User, admin_crm: Crm, arranged_maria: int
) -> None:
    admin_crm.set_field_sensitive("precinct", sensitive=True)
    client.force_login(volunteer_user)

    edit_form = client.get(f"/contacts/{arranged_maria}/edit/").text
    new_form = client.get("/contacts/new/").text

    assert 'name="precinct"' not in edit_form
    assert "1043" not in edit_form
    assert 'name="precinct"' not in new_form
