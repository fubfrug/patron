"""Save Contact checks for a Suggested match before it saves a new Contact (issue #86).

If the details match or resemble an existing Contact, the new Contact page shows again with a
"Check first:" notice and saves nothing. Save anyway creates the Contact and records a
Suggested match for each Contact the notice named.
"""

from __future__ import annotations

from django.contrib.auth.models import User
from django.test import Client

from patron.core.contact_editing import CHECKED_MATCH_INPUT, SAVE_ANYWAY_BUTTON
from patron.core.contact_matching import UNEXPLAINED_REASON, Reason, reason_label
from patron.core.crm import Crm
from tests.test_contact_edit_mode import part_of

SAVE_ANYWAY = {SAVE_ANYWAY_BUTTON: "1"}


def notice_of(page: str) -> str:
    """Return the "Check first:" notice of the page."""
    return part_of(page, '<div class="notice check-first"', "</div>")


def test_a_same_email_match_shows_the_notice_and_saves_nothing(
    staff_client: Client, crm: Crm
) -> None:
    maria = crm.create_contact(
        {"kind": "person", "name": "Maria Delgado", "email": "maria@example.org"}
    )

    response = staff_client.post(
        "/contacts/new/",
        {"kind": "person", "name": "Mari Delgado", "email": "Maria@Example.org"},
    )

    assert response.status_code == 200
    notice = notice_of(response.text)
    assert "<strong>Check first:</strong>" in notice
    assert f'<a href="/contacts/{maria.id}/">Maria Delgado</a>' in notice
    assert "Same email" in notice
    assert [contact.id for contact in crm.search_contacts("Delgado")] == [maria.id]
    assert crm.suggested_matches() == []


def test_the_notice_comes_before_the_overview_and_keeps_what_was_typed(
    staff_client: Client, crm: Crm
) -> None:
    crm.create_contact({"kind": "person", "name": "Maria Delgado", "email": "maria@example.org"})

    page = staff_client.post(
        "/contacts/new/",
        {
            "kind": "person",
            "name": "Mari Delgado",
            "email": "maria@example.org",
            "note-text": "Met at the block walk",
        },
    ).text

    assert page.index('<nav class="tabs"') < page.index("Check first:")
    assert page.index("Check first:") < page.index('id="first-note"')
    assert 'value="Mari Delgado"' in page
    assert "Met at the block walk</textarea>" in page


def test_a_same_name_and_zip_suggestion_shows_the_notice_and_saves_nothing(
    staff_client: Client, crm: Crm
) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})

    response = staff_client.post(
        "/contacts/new/",
        {"kind": "person", "name": " maria delgado", "postal_code": "76110-1234"},
    )

    notice = notice_of(response.text)
    assert f'<a href="/contacts/{maria.id}/">Maria Delgado</a>' in notice
    assert "Same name and ZIP" in notice
    assert [contact.id for contact in crm.search_contacts("Delgado")] == [maria.id]


def test_the_notice_names_each_existing_contact_with_its_reason(
    staff_client: Client, crm: Crm
) -> None:
    by_zip = crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})
    by_phone = crm.create_contact(
        {"kind": "person", "name": "Luis Delgado", "phone": "(817) 555-0100"}
    )

    notice = notice_of(
        staff_client.post(
            "/contacts/new/",
            {
                "kind": "person",
                "name": "Maria Delgado",
                "postal_code": "76110",
                "phone": "817-555-0100",
            },
        ).text
    )

    assert f'<a href="/contacts/{by_zip.id}/">Maria Delgado</a>: Same name and ZIP' in notice
    assert f'<a href="/contacts/{by_phone.id}/">Luis Delgado</a>: Same phone' in notice


def test_save_anyway_creates_the_contact_and_records_a_suggested_match_for_each(
    staff_client: Client, crm: Crm
) -> None:
    by_zip = crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})
    by_phone = crm.create_contact(
        {"kind": "person", "name": "Luis Delgado", "phone": "(817) 555-0100"}
    )
    details = {
        "kind": "person",
        "name": "Maria Delgado",
        "postal_code": "76110",
        "phone": "817-555-0100",
        "note-text": "Met at the block walk",
    }

    staff_client.post("/contacts/new/", details)
    saved = staff_client.post(
        "/contacts/new/",
        {**details, **SAVE_ANYWAY, CHECKED_MATCH_INPUT: [by_zip.id, by_phone.id]},
    )

    [new_id] = {contact.id for contact in crm.search_contacts("Delgado")} - {by_zip.id, by_phone.id}
    assert saved.url == f"/contacts/{new_id}/"
    assert [note.text for note in crm.get_contact(new_id).notes] == ["Met at the block walk"]
    pairs = {
        (match.contact.id, match.matched_contact.id, match.reason)
        for match in crm.suggested_matches()
    }
    assert pairs == {
        (new_id, by_zip.id, "Same name and ZIP"),
        (new_id, by_phone.id, "Same phone"),
    }


def test_save_anyway_records_a_suggested_match_for_a_same_email_match(
    staff_client: Client, crm: Crm
) -> None:
    maria = crm.create_contact(
        {"kind": "person", "name": "Maria Delgado", "email": "maria@example.org"}
    )

    staff_client.post(
        "/contacts/new/",
        {
            "kind": "person",
            "name": "Mari Delgado",
            "email": "maria@example.org",
            **SAVE_ANYWAY,
            CHECKED_MATCH_INPUT: [maria.id],
        },
    )

    [match] = crm.suggested_matches()
    assert match.matched_contact.id == maria.id
    assert match.contact.heading == "Mari Delgado"
    assert match.reason == "Same email"


def test_save_anyway_shows_the_notice_again_for_a_contact_it_did_not_name(
    staff_client: Client, crm: Crm
) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Delgado", "phone": "817-555-0100"})

    response = staff_client.post(
        "/contacts/new/",
        {
            "kind": "person",
            "name": "Maria Delgado",
            "postal_code": "76110",
            "phone": "817-555-0100",
            **SAVE_ANYWAY,
            CHECKED_MATCH_INPUT: [maria.id],
        },
    )

    assert response.status_code == 200
    assert f'<a href="/contacts/{luis.id}/">Luis Delgado</a>' in notice_of(response.text)
    assert len(crm.search_contacts("Delgado")) == 2
    assert crm.suggested_matches() == []


def test_save_contact_after_the_notice_still_checks_first(staff_client: Client, crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})

    response = staff_client.post(
        "/contacts/new/",
        {
            "kind": "person",
            "name": "Maria Delgado",
            "postal_code": "76110",
            CHECKED_MATCH_INPUT: [maria.id],
        },
    )

    assert "Check first:" in response.text
    assert len(crm.search_contacts("Delgado")) == 1


def test_the_notice_offers_save_anyway_with_each_named_contact(
    staff_client: Client, crm: Crm
) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})

    page = staff_client.post(
        "/contacts/new/",
        {"kind": "person", "name": "Maria Delgado", "postal_code": "76110"},
    ).text

    button = f'<button type="submit" name="{SAVE_ANYWAY_BUTTON}" value="1">Save anyway</button>'
    assert button in page
    assert f'<input type="hidden" name="{CHECKED_MATCH_INPUT}" value="{maria.id}">' in page


def test_details_that_match_nothing_save_on_the_first_press(staff_client: Client, crm: Crm) -> None:
    crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})

    response = staff_client.post(
        "/contacts/new/",
        {"kind": "person", "name": "Maria Delgado", "postal_code": "75201"},
    )

    assert response.status_code == 302
    assert len(crm.search_contacts("Maria Delgado")) == 2
    assert crm.suggested_matches() == []


def test_a_check_with_a_bad_checked_match_value_shows_the_notice(
    staff_client: Client, crm: Crm
) -> None:
    crm.create_contact({"kind": "person", "name": "Maria Delgado", "postal_code": "76110"})

    response = staff_client.post(
        "/contacts/new/",
        {
            "kind": "person",
            "name": "Maria Delgado",
            "postal_code": "76110",
            **SAVE_ANYWAY,
            CHECKED_MATCH_INPUT: ["not-a-number"],
        },
    )

    assert response.status_code == 200
    assert "Check first:" in response.text


def test_a_reason_from_a_sensitive_field_is_hidden_from_a_reader_who_may_not_see_it() -> None:
    """A reader without `core:contact.read_sensitive` never sees which Sensitive value matched.

    Through the page such a reader can't type a Sensitive field at all, so `Crm` refuses the
    details before it checks them. The notice still uses the same rule as the Suggested
    matches page, so this test checks that rule for each reason.
    """
    assert reason_label(Reason.PHONE, frozenset({"phone"})) == UNEXPLAINED_REASON
    assert reason_label(Reason.NAME_AND_ZIP, frozenset({"postal_code"})) == UNEXPLAINED_REASON
    assert reason_label(Reason.EMAIL, frozenset({"email"})) == UNEXPLAINED_REASON
    assert reason_label(Reason.EMAIL, frozenset({"phone"})) == "Same email"


def test_a_reader_without_sensitive_access_sees_only_visible_details_of_a_named_contact(
    client: Client, volunteer_user: User, admin_crm: Crm
) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)
    maria = admin_crm.create_contact(
        {"kind": "person", "name": "Maria Delgado", "postal_code": "76110", "phone": "817-555-0199"}
    )
    client.force_login(volunteer_user)

    notice = notice_of(
        client.post(
            "/contacts/new/",
            {"kind": "person", "name": "Maria Delgado", "postal_code": "76110"},
        ).text
    )

    assert f'<a href="/contacts/{maria.id}/">Maria Delgado</a>: Same name and ZIP' in notice
    assert "555" not in notice
