"""Staff create and edit a Contact on the Contact page itself, with each field in place."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm

CORE_TEMPLATES = Path(__file__).parent.parent / "patron/core/templates/core"


def part_of(page: str, start: str, end: str) -> str:
    """Return the page from `start` to the first `end` after it."""
    begin = page.index(start)
    return page[begin : page.index(end, begin)]


def test_the_new_contact_page_is_the_contact_page_in_edit_mode(staff_client: Client) -> None:
    page = staff_client.get("/contacts/new/").text

    assert 'class="main-menu"' in page
    assert '<header class="record-header">' in page
    assert '<aside class="inspector"' in page
    assert '<nav class="tabs"' in page
    assert 'class="contact editing"' in page
    assert '<button type="submit">Save Contact</button>' in page
    assert ">Cancel</a>" in page
    assert not (CORE_TEMPLATES / "contact_form.html").exists()


def test_a_new_contact_has_a_person_or_organization_switch_and_the_name_in_the_header(
    staff_client: Client,
) -> None:
    header = part_of(
        staff_client.get("/contacts/new/").text, '<header class="record-header">', "</header>"
    )

    assert "<legend>Kind</legend>" in header
    assert 'type="radio" name="kind" value="person"' in header
    assert 'type="radio" name="kind" value="organization"' in header
    assert 'name="name"' in header
    assert 'name="preferred_name"' in header


def positions(page: str, *texts: str) -> list[int]:
    """Return where each text first appears in the page."""
    return [page.index(text) for text in texts]


@pytest.fixture
def two_layouts(admin_crm: Crm) -> None:
    """Give people and organizations different layouts, and add a custom field."""
    admin_crm.add_custom_field("precinct", "Precinct")
    admin_crm.set_contact_layout(
        "person",
        [
            ("Reach her", ("phone", "email")),
            ("Greeting", ("form_of_address",)),
            ("Notes", ("notes",)),
        ],
    )
    admin_crm.set_contact_layout("organization", [("Office", ("street_address", "city"))])


def test_the_inspector_shows_the_layout_sections_in_the_admins_order_with_inputs(
    staff_client: Client, two_layouts: None
) -> None:
    page = staff_client.get("/contacts/new/").text
    inspector = part_of(page, '<aside class="inspector"', "</aside>")

    in_order = ["<h2>Reach her</h2>", 'name="phone"', 'name="email"', "<h2>Greeting</h2>"]
    in_order.append('name="form_of_address"')

    found = positions(inspector, *in_order)

    assert found == sorted(found)
    assert "<h2>Notes</h2>" not in inspector
    assert 'name="kind"' not in inspector
    assert 'name="name"' not in inspector


def test_fields_the_layout_does_not_place_show_under_other_fields_on_the_grid(
    staff_client: Client, two_layouts: None
) -> None:
    page = staff_client.get("/contacts/new/").text
    other = part_of(page, '<h2 id="other-fields">Other fields</h2>', "</section>")

    for name in ["street_address", "city", "state", "postal_code", "precinct", "do_not_contact"]:
        assert f'name="{name}"' in other, name
    for name in ["phone", "email", "form_of_address", "name", "kind"]:
        assert f'name="{name}"' not in other, name
    assert '<div class="fields">' in other


def test_switching_the_kind_shows_that_layout_and_keeps_what_was_typed(
    staff_client: Client, crm: Crm, two_layouts: None
) -> None:
    switched = staff_client.post(
        "/contacts/new/",
        {
            "kind": "organization",
            "name": "Tarrant Labor Council",
            "phone": "817-555-0100",
            "precinct": "1043",
            "note-text": "Met at the picnic",
            "show-kind": "kind",
        },
    )
    page = switched.text
    inspector = part_of(page, '<aside class="inspector"', "</aside>")

    assert switched.status_code == 200
    assert crm.search_contacts("Tarrant") == []
    assert '<input type="radio" name="kind" value="organization"' in page
    assert 'value="organization" required id="id_kind_1" checked' in page
    assert "<h2>Office</h2>" in inspector
    assert "<h2>Reach her</h2>" not in inspector
    assert 'value="Tarrant Labor Council"' in page
    assert 'value="817-555-0100"' in page
    assert 'value="1043"' in page
    assert "Met at the picnic</textarea>" in page
    assert "errorlist" not in page
    assert 'aria-invalid="true"' not in page


def test_a_new_contact_and_its_first_note_are_saved_together(
    staff_client: Client, crm: Crm, staff_user: User
) -> None:
    created = staff_client.post(
        "/contacts/new/",
        {"kind": "person", "name": "Maria Ortega", "note-text": "Met at the block walk"},
    )

    [contact] = crm.search_contacts("Maria Ortega")
    [note] = crm.get_contact(contact.id).notes
    assert created.url == f"/contacts/{contact.id}/"
    assert note.text == "Met at the block walk"
    assert note.author == staff_user
    assert note.is_sensitive is False


def test_a_new_contact_with_no_first_note_has_no_notes(staff_client: Client, crm: Crm) -> None:
    staff_client.post("/contacts/new/", {"kind": "person", "name": "Maria Ortega", "note-text": ""})

    [contact] = crm.search_contacts("Maria Ortega")
    assert crm.get_contact(contact.id).notes == ()


def test_a_refused_first_note_creates_no_contact(
    client: Client, volunteer_user: User, crm: Crm
) -> None:
    client.force_login(volunteer_user)

    response = client.post(
        "/contacts/new/",
        {
            "kind": "person",
            "name": "Maria Ortega",
            "note-text": "Avoid mentioning her ex-spouse",
            "note-sensitive": "on",
        },
    )

    assert response.status_code == 403
    assert crm.search_contacts("Maria Ortega") == []


def test_a_new_contact_shows_only_the_overview_tab(staff_client: Client) -> None:
    tabs = part_of(staff_client.get("/contacts/new/").text, '<nav class="tabs"', "</nav>")

    assert 'aria-current="page">Overview</a>' in tabs
    assert "Notes" not in tabs
    assert "Relationships" not in tabs


def test_an_edited_contact_keeps_its_tabs(staff_client: Client, crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    tabs = part_of(
        staff_client.get(f"/contacts/{contact.id}/edit/").text, '<nav class="tabs"', "</nav>"
    )

    assert ">Overview</a>" in tabs
    assert ">Notes</a>" in tabs
    assert ">Relationships</a>" in tabs


def test_a_sensitive_field_a_reader_cannot_see_has_no_input_and_stays_unchanged_on_save(
    client: Client, volunteer_user: User, admin_crm: Crm, crm: Crm
) -> None:
    contact = crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0142"}
    )
    admin_crm.set_field_sensitive("phone", sensitive=True)
    client.force_login(volunteer_user)

    edit_page = client.get(f"/contacts/{contact.id}/edit/").text
    client.post(
        f"/contacts/{contact.id}/edit/",
        {"kind": "person", "name": "Maria Ortega", "email": "maria@example.org", "phone": ""},
    )

    saved = crm.get_contact(contact.id)
    assert 'name="phone"' not in edit_page
    assert "817-555-0142" not in edit_page
    assert saved.fields["phone"] == "817-555-0142"
    assert saved.fields["email"] == "maria@example.org"


def test_a_validation_error_keeps_edit_mode_with_the_error_under_its_field(
    staff_client: Client, crm: Crm
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    response = staff_client.post(
        f"/contacts/{contact.id}/edit/",
        {"kind": "person", "name": "Maria Ortega", "email": "not an email"},
    )
    email_field = part_of(response.text, '<div class="field-email">', "</div>")

    assert response.status_code == 200
    assert '<button type="submit">Save Contact</button>' in response.text
    found = positions(email_field, 'name="email"', "Enter a valid email address.")

    assert found == sorted(found)
    assert 'aria-invalid="true"' in email_field
    assert crm.get_contact(contact.id).fields["email"] == ""


def test_a_new_contact_with_an_error_keeps_the_kind_and_the_first_note(
    staff_client: Client, two_layouts: None
) -> None:
    response = staff_client.post(
        "/contacts/new/",
        {"kind": "organization", "name": "", "note-text": "Met at the picnic"},
    )

    assert response.status_code == 200
    assert "<h2>Office</h2>" in response.text
    assert "Met at the picnic</textarea>" in response.text
    assert "This field is required." in part_of(response.text, '<div class="field-name">', "</ul>")


def test_the_edit_button_opens_edit_mode_and_saved_values_show_where_their_inputs_were(
    staff_client: Client, crm: Crm, two_layouts: None
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    saved_page = staff_client.get(f"/contacts/{contact.id}/?q=Maria").text

    edit_page = staff_client.get(f"/contacts/{contact.id}/edit/?q=Maria").text
    saved = staff_client.post(
        f"/contacts/{contact.id}/edit/?q=Maria",
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0100"},
    )
    page = staff_client.get(saved.url).text
    edit_inspector = part_of(edit_page, '<aside class="inspector"', "</aside>")
    saved_inspector = part_of(page, '<aside class="inspector"', "</aside>")

    assert f'href="/contacts/{contact.id}/edit/"' in saved_page
    assert "<h2>Reach her</h2>" in edit_inspector
    assert 'name="phone"' in edit_inspector
    assert saved.url == f"/contacts/{contact.id}/?q=Maria"
    assert "<h2>Reach her</h2>" in saved_inspector
    assert "817-555-0100" in saved_inspector


def test_an_invalid_first_note_shows_its_error_and_saves_nothing(
    staff_client: Client, crm: Crm
) -> None:
    response = staff_client.post(
        "/contacts/new/",
        {"kind": "person", "name": "Maria Ortega", "note-text": "hello\x00world"},
    )

    assert response.status_code == 200
    assert "Null characters are not allowed." in response.text
    assert crm.search_contacts("Maria Ortega") == []


def test_pressing_enter_in_a_field_saves_the_contact(staff_client: Client) -> None:
    """The browser presses a form's first submit button, so Save Contact must come first."""
    page = staff_client.get("/contacts/new/").text
    form = part_of(page, '<form class="contact editing"', "</form>")

    assert form.index('<button type="submit">Save Contact</button>') == form.index("<button")
    assert form.index("Save Contact") < form.index('name="show-kind"')
