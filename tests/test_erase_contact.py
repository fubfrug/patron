"""Seam 1: staff erase a Contact through `Crm` to honor a request to be forgotten."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.db import ProgrammingError, connection, transaction
from django.utils import timezone

from patron.core.audit_actor import user_actor
from patron.core.contact_erasure import AUDIT_REDACTION_SETTING
from patron.core.crm import ContactNotFoundError, Crm
from patron.core.models import AuditEntry
from patron.core.permissions import PermissionDeniedError

ERASE = "core:contact.erase"


@pytest.fixture
def eraser_user(admin_crm: Crm) -> User:
    """A user who may read, write, and erase Contacts, Sensitive data included."""
    eraser = User.objects.create_user(username="privacy-officer")
    role = admin_crm.create_role(
        "Privacy officer",
        ["core:contact.read", "core:contact.write", "core:contact.read_sensitive", ERASE],
    )
    admin_crm.create_group("Privacy", role_ids=[role.id], member_ids=[eraser.id])
    return eraser


@pytest.fixture
def eraser_crm(eraser_user: User) -> Crm:
    return Crm(eraser_user)


def test_erasing_a_contact_removes_its_notes(eraser_crm: Crm) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    eraser_crm.add_note(contact.id, "Gave at the spring gala.")
    eraser_crm.add_note(contact.id, "Recovering from surgery.", sensitive=True)

    eraser_crm.erase_contact(contact.id)

    assert eraser_crm.get_contact(contact.id).notes == ()


def test_erasing_a_contact_clears_its_preferences_and_contact_details(
    eraser_crm: Crm, admin_crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    contact = eraser_crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "preferred_name": "Mari",
            "form_of_address": "Judge Ortega",
            "email": "maria@example.org",
            "phone": "817-555-0101",
            "preferred_contact_method": "email",
            "precinct": "1234",
        }
    )

    eraser_crm.erase_contact(contact.id)

    fields = eraser_crm.get_contact(contact.id).fields
    assert fields["preferred_name"] == ""
    assert fields["form_of_address"] == ""
    assert fields["email"] == ""
    assert fields["phone"] == ""
    assert fields["preferred_contact_method"] == ""
    assert fields["precinct"] == ""


def test_erasing_keeps_the_name_and_address_that_campaign_finance_reports_need(
    eraser_crm: Crm,
) -> None:
    contact = eraser_crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "street_address": "100 Main St",
            "city": "Fort Worth",
            "state": "TX",
            "postal_code": "76102",
        }
    )

    eraser_crm.erase_contact(contact.id)

    fields = eraser_crm.get_contact(contact.id).fields
    assert (fields["kind"], fields["name"]) == ("person", "Maria Ortega")
    assert (fields["street_address"], fields["city"]) == ("100 Main St", "Fort Worth")
    assert (fields["state"], fields["postal_code"]) == ("TX", "76102")


def test_an_erased_contact_is_marked_do_not_contact(eraser_crm: Crm) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    eraser_crm.erase_contact(contact.id)

    assert eraser_crm.get_contact(contact.id).fields["do_not_contact"] is True


def test_erasing_a_contact_removes_its_tags_and_relationships(eraser_crm: Crm) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = eraser_crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    eraser_crm.add_tag(contact.id, "Precinct chair")
    eraser_crm.add_relationship(luis.id, "spouse", contact.id)

    eraser_crm.erase_contact(contact.id)

    assert eraser_crm.contact_tags(contact.id) == []
    assert eraser_crm.contact_relationships(contact.id) == []
    assert eraser_crm.contact_relationships(luis.id) == []


def test_erasing_needs_its_own_permission_beyond_writing_contacts(crm: Crm) -> None:
    contact = crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0101"}
    )
    crm.add_note(contact.id, "Gave at the spring gala.")

    with pytest.raises(PermissionDeniedError, match=ERASE):
        crm.erase_contact(contact.id)

    assert crm.get_contact(contact.id).fields["phone"] == "817-555-0101"
    assert len(crm.get_contact(contact.id).notes) == 1


def test_the_admin_preset_role_may_erase(admin_crm: Crm) -> None:
    assert ERASE in admin_crm.permissions()


def test_erasing_a_contact_that_does_not_exist_fails(eraser_crm: Crm) -> None:
    with pytest.raises(ContactNotFoundError):
        eraser_crm.erase_contact(999_999)


def erasure_entry(crm: Crm, contact_id: int) -> AuditEntry:
    [entry] = [
        entry
        for entry in crm.contact_history(contact_id)
        if entry.event_type == "contact_erasure.created"
    ]
    return entry


def test_an_erasure_writes_an_audit_entry_of_what_was_erased_and_when(
    eraser_crm: Crm, eraser_user: User, admin_crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    contact = eraser_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "email": "maria@example.org", "precinct": "12"}
    )
    luis = eraser_crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    eraser_crm.add_note(contact.id, "Gave at the spring gala.")
    eraser_crm.add_note(contact.id, "Recovering from surgery.", sensitive=True)
    eraser_crm.add_tag(contact.id, "Precinct chair")
    eraser_crm.add_relationship(contact.id, "spouse", luis.id)
    before = timezone.now()

    eraser_crm.erase_contact(contact.id)

    entry = erasure_entry(eraser_crm, contact.id)
    assert entry.actor == user_actor(eraser_user)
    assert entry.contact_id == contact.id
    assert before - timedelta(seconds=5) <= entry.occurred_at <= timezone.now()
    assert entry.changes["erased_fields"]["new"] == ["email", "custom_values"]
    assert entry.changes["notes_erased"]["new"] == 2
    assert entry.changes["tags_erased"]["new"] == 1
    assert entry.changes["relationships_erased"]["new"] == 1


def test_the_audit_trail_keeps_none_of_the_erased_content(eraser_crm: Crm, admin_crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    contact = eraser_crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "preferred_name": "Mari",
            "email": "maria@example.org",
            "phone": "817-555-0101",
            "precinct": "Precinct 1234",
        }
    )
    eraser_crm.update_contact(contact.id, {"phone": "817-555-0199"})
    eraser_crm.add_note(contact.id, "Recovering from surgery.", sensitive=True)
    eraser_crm.add_tag(contact.id, "Lapsed volunteer")

    eraser_crm.erase_contact(contact.id)

    trail = json.dumps([entry.changes for entry in AuditEntry.objects.all()])
    erased = ['Mari"', "maria@example.org", "817-555-01", "Precinct 1234", "surgery", "Lapsed"]
    assert [content for content in erased if content in trail] == []
    assert "Maria Ortega" in trail


def test_an_erasure_keeps_the_shape_of_the_earlier_history(eraser_crm: Crm) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    eraser_crm.update_contact(contact.id, {"phone": "817-555-0101"})
    history_before = [
        (entry.sequence, entry.event_type) for entry in eraser_crm.contact_history(contact.id)
    ]

    eraser_crm.erase_contact(contact.id)

    history = eraser_crm.contact_history(contact.id)
    assert [(entry.sequence, entry.event_type) for entry in history][:2] == history_before
    assert history[1].changes == {"phone": {"old": None, "new": None}}


def test_a_reader_without_sensitive_access_sees_the_erasure_without_sensitive_fields(
    eraser_crm: Crm, admin_crm: Crm, volunteer_user: User
) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)
    contact = eraser_crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "email": "maria@example.org",
            "phone": "817-555-0101",
        }
    )

    eraser_crm.erase_contact(contact.id)

    entry = erasure_entry(Crm(volunteer_user), contact.id)
    assert entry.changes["erased_fields"]["new"] == ["email"]
    assert erasure_entry(eraser_crm, contact.id).changes["erased_fields"]["new"] == [
        "email",
        "phone",
    ]


def test_an_erasure_also_clears_the_history_of_contacts_merged_into_this_one(
    eraser_crm: Crm,
) -> None:
    kept = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = eraser_crm.create_contact(
        {"kind": "person", "name": "María Ortega", "email": "maria@example.org"}
    )
    eraser_crm.add_note(absorbed.id, "Recovering from surgery.")
    eraser_crm.merge_contacts(kept.id, absorbed.id)

    eraser_crm.erase_contact(kept.id)

    trail = json.dumps([entry.changes for entry in AuditEntry.objects.all()])
    assert "maria@example.org" not in trail
    assert "surgery" not in trail


def test_the_audit_trail_refuses_a_redaction_that_changes_more_than_values(
    eraser_crm: Crm,
) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    attempts = [
        "UPDATE audit_entries SET actor = 'someone else' WHERE contact_id = %s",
        'UPDATE audit_entries SET changes = \'{"name": {"old": null, "new": "Forged"}}\''
        " WHERE contact_id = %s",
        "UPDATE audit_entries SET changes = '{}' WHERE contact_id = %s",
    ]

    for attempt in attempts:
        with (
            pytest.raises(ProgrammingError, match="Refused a redaction"),
            transaction.atomic(),
            connection.cursor() as cursor,
        ):
            cursor.execute("SELECT set_config(%s, 'on', true)", [AUDIT_REDACTION_SETTING])
            cursor.execute(attempt, [contact.id])
