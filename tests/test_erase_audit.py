"""Seam 1: an erasure records what it erased and when, and the audit trail keeps no erased content.

The audit trail is append-only (ADR 0007). The one exception: inserting a `contact_erasures` row,
which needs an audit actor and is itself audited, blanks the values that row names in the
erased Contact's earlier audit rows.
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.db import ProgrammingError, connection, transaction
from django.utils import timezone

from patron.core.audit_actor import user_actor
from patron.core.crm import Crm
from patron.core.models import AuditEntry


def erasure_entry(crm: Crm, contact_id: int) -> AuditEntry:
    [entry] = [
        entry
        for entry in crm.contact_history(contact_id)
        if entry.event_type == "contact_erasure.created"
    ]
    return entry


def whole_audit_trail() -> str:
    return json.dumps([entry.changes for entry in AuditEntry.objects.all()])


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
    assert entry.changes["erased_fields"]["new"] == ["email", "precinct"]
    assert entry.changes["notes_erased"]["new"] == 1
    assert entry.changes["sensitive_notes_erased"]["new"] == 1
    assert entry.changes["tags_erased"]["new"] == 1
    assert entry.changes["relationships_erased"]["new"] == 1


def test_a_reader_without_sensitive_access_gets_no_hint_of_erased_sensitive_data(
    eraser_crm: Crm, admin_crm: Crm, volunteer_user: User
) -> None:
    admin_crm.add_custom_field("diagnosis", "Diagnosis")
    admin_crm.set_field_sensitive("diagnosis", sensitive=True)
    admin_crm.set_field_sensitive("phone", sensitive=True)
    contact = eraser_crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "email": "maria@example.org",
            "phone": "817-555-0101",
            "diagnosis": "Asthma",
        }
    )
    eraser_crm.add_note(contact.id, "Recovering from surgery.", sensitive=True)

    eraser_crm.erase_contact(contact.id)

    seen_by_volunteer = erasure_entry(Crm(volunteer_user), contact.id).changes
    assert seen_by_volunteer["erased_fields"]["new"] == ["email"]
    assert seen_by_volunteer["notes_erased"]["new"] == 0
    assert "sensitive_notes_erased" not in seen_by_volunteer
    seen_by_eraser = erasure_entry(eraser_crm, contact.id).changes
    assert seen_by_eraser["erased_fields"]["new"] == ["email", "phone", "diagnosis"]
    assert seen_by_eraser["sensitive_notes_erased"]["new"] == 1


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
    luis = eraser_crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    eraser_crm.update_contact(contact.id, {"phone": "817-555-0199"})
    eraser_crm.add_note(contact.id, "Recovering from surgery.", sensitive=True)
    eraser_crm.add_tag(contact.id, "Lapsed volunteer")
    eraser_crm.add_relationship(luis.id, "spouse", contact.id)

    eraser_crm.erase_contact(contact.id)

    trail = whole_audit_trail()
    erased = ['Mari"', "maria@example.org", "817-555-01", "Precinct 1234", "surgery", "Lapsed"]
    assert [content for content in erased if content in trail] == []
    assert '"spouse"' not in trail
    assert "Maria Ortega" in trail


def test_an_erasure_keeps_the_shape_of_the_earlier_history(eraser_crm: Crm) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    eraser_crm.update_contact(contact.id, {"phone": "817-555-0101"})
    history_before = [
        (entry.sequence, entry.actor, entry.event_type)
        for entry in eraser_crm.contact_history(contact.id)
    ]

    eraser_crm.erase_contact(contact.id)

    history = eraser_crm.contact_history(contact.id)
    assert [(entry.sequence, entry.actor, entry.event_type) for entry in history][:2] == (
        history_before
    )
    assert history[1].changes == {"phone": {"old": None, "new": None}}


def test_an_erasure_leaves_other_contacts_history_alone(eraser_crm: Crm) -> None:
    eraser_crm.create_contact({"kind": "person", "name": "Luis Ortega", "phone": "817-555-0102"})
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    eraser_crm.erase_contact(contact.id)

    assert "817-555-0102" in whole_audit_trail()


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

    trail = whole_audit_trail()
    assert "maria@example.org" not in trail
    assert "surgery" not in trail


def test_the_history_of_an_erased_contact_merged_away_stays_readable(
    eraser_crm: Crm, volunteer_user: User
) -> None:
    kept = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    erased = eraser_crm.create_contact({"kind": "person", "name": "María Ortega"})
    eraser_crm.erase_contact(erased.id)

    eraser_crm.merge_contacts(kept.id, erased.id)

    for reader in (eraser_crm, Crm(volunteer_user)):
        events = [entry.event_type for entry in reader.contact_history(kept.id)]
        assert events.count("contact_erasure.created") == 1
        assert events.count("contact_erasure.updated") == 1


def test_a_direct_update_of_the_audit_trail_is_refused_even_with_an_actor(
    eraser_crm: Crm,
) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    blank_name = '{"name": {"old": null, "new": null}}'

    with (
        pytest.raises(ProgrammingError, match="Refused UPDATE on audit_entries"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT set_config('patron.audit_actor', 'user:1', true)")
        cursor.execute(
            "UPDATE audit_entries SET changes = %s WHERE contact_id = %s", [blank_name, contact.id]
        )


def test_an_erasure_record_with_no_actor_is_refused(eraser_crm: Crm) -> None:
    contact = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with (
        pytest.raises(ProgrammingError, match="with no audit actor"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            """
            INSERT INTO contact_erasures (
                contact_id, erased_fields, notes_erased, sensitive_notes_erased, tags_erased,
                relationships_erased, plugins, audit_redactions
            )
            VALUES (%s, '{}', 0, 0, 0, 0, '{}', '{"contacts": {"columns": ["name"]}}')
            """,
            [contact.id],
        )


@pytest.mark.parametrize(
    "forgery",
    [
        "UPDATE audit_entries SET actor = 'someone else'",
        """UPDATE audit_entries SET changes = '{"name": {"old": null, "new": "Forged"}}'""",
        "UPDATE audit_entries SET changes = '{}'",
    ],
)
def test_a_trigger_may_only_blank_values_in_the_audit_trail(crm: Crm, forgery: str) -> None:
    crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with (
        pytest.raises(ProgrammingError, match="Refused a redaction"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        # A trigger runs below the top level, as the erasure's redaction does.
        cursor.execute(
            f"""
            CREATE FUNCTION forge_audit_entries() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN {forgery}; RETURN NULL; END;
            $$;
            CREATE TRIGGER forge AFTER INSERT ON sensitive_fields
            FOR EACH ROW EXECUTE FUNCTION forge_audit_entries();
            SELECT set_config('patron.audit_actor', 'user:1', true);
            INSERT INTO sensitive_fields (field_name) VALUES ('phone');
            """
        )
