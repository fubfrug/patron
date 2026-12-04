"""Seam 1: staff merge two Contacts through `Crm` to fix a duplicate."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.audit_actor import user_actor
from patron.core.crm import ContactNotFoundError, Crm
from patron.core.permissions import CONTACT_READ, PermissionDeniedError


def related(crm: Crm, contact_id: int) -> list[tuple[str, str]]:
    return [(link.label, link.contact.heading) for link in crm.contact_relationships(contact_id)]


def note_texts(crm: Crm, contact_id: int) -> list[str]:
    return sorted(note.text for note in crm.get_contact(contact_id).notes)


def test_the_kept_contact_gets_the_absorbed_contacts_notes(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    crm.add_note(kept.id, "Met at the county convention.")
    crm.add_note(absorbed.id, "Gave at the spring gala.")

    crm.merge_contacts(kept.id, absorbed.id)

    assert note_texts(crm, kept.id) == ["Gave at the spring gala.", "Met at the county convention."]


def test_the_kept_contact_gets_the_absorbed_contacts_tags_once_each(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    crm.add_tag(kept.id, "Precinct chair")
    crm.add_tag(absorbed.id, "precinct chair")
    crm.add_tag(absorbed.id, "Donor")

    crm.merge_contacts(kept.id, absorbed.id)

    assert crm.contact_tags(kept.id) == ["Donor", "Precinct chair"]


def test_the_kept_contact_gets_the_absorbed_contacts_relationships(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})
    crm.add_relationship(kept.id, "spouse", luis.id)
    crm.add_relationship(luis.id, "spouse", absorbed.id)
    crm.add_relationship(absorbed.id, "employer", council.id)
    crm.add_relationship(absorbed.id, "household", kept.id)

    crm.merge_contacts(kept.id, absorbed.id)

    assert related(crm, kept.id) == [
        ("Employer", "Tarrant Labor Council"),
        ("Spouse", "Luis Ortega"),
    ]
    assert related(crm, council.id) == [("Employee", "Maria Ortega")]


def test_looking_up_the_absorbed_contact_returns_the_kept_contact(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})

    crm.merge_contacts(kept.id, absorbed.id)

    assert crm.get_contact(absorbed.id).id == kept.id
    assert [contact.id for contact in crm.search_contacts("Ortega")] == [kept.id]


def test_a_contact_merged_twice_still_leads_to_the_last_kept_contact(crm: Crm) -> None:
    first = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    second = crm.create_contact({"kind": "person", "name": "María Ortega"})
    third = crm.create_contact({"kind": "person", "name": "M. Ortega"})

    crm.merge_contacts(second.id, first.id)
    crm.merge_contacts(third.id, second.id)

    assert crm.get_contact(first.id).id == third.id
    assert crm.get_contact(second.id).id == third.id


def test_the_merge_writes_an_audit_entry_naming_both_contacts(
    crm: Crm, staff_user: User, volunteer_user: User
) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})

    crm.merge_contacts(kept.id, absorbed.id)

    for reader in [crm, Crm(volunteer_user)]:
        [merge] = [
            entry
            for entry in reader.contact_history(kept.id)
            if entry.event_type == "contact_merge.created"
        ]
        assert merge.actor == user_actor(staff_user)
        assert merge.changes["absorbed_contact_id"]["new"] == absorbed.id
        assert merge.changes["kept_contact_id"]["new"] == kept.id


def test_a_contact_cannot_be_merged_with_itself(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(ValidationError, match="two different Contacts"):
        crm.merge_contacts(maria.id, maria.id)

    assert crm.get_contact(maria.id).id == maria.id


def test_merging_an_unknown_contact_is_not_found(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(ContactNotFoundError):
        crm.merge_contacts(maria.id, maria.id + 1000)


def test_merging_needs_contact_write(admin_crm: Crm) -> None:
    reader = User.objects.create_user(username="reader")
    role = admin_crm.create_role("Reader", [CONTACT_READ])
    admin_crm.create_group("Readers", role_ids=[role.id], member_ids=[reader.id])
    kept = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = admin_crm.create_contact({"kind": "person", "name": "María Ortega"})

    with pytest.raises(PermissionDeniedError):
        Crm(reader).merge_contacts(kept.id, absorbed.id)

    assert admin_crm.get_contact(absorbed.id).id == absorbed.id


def test_the_kept_contacts_history_includes_the_absorbed_contacts_history(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})

    crm.merge_contacts(kept.id, absorbed.id)

    created = [
        entry.row_id
        for entry in crm.contact_history(kept.id)
        if entry.event_type == "contact.created"
    ]
    assert created == [kept.id, absorbed.id]


@pytest.mark.parametrize("marked", ["kept", "absorbed"])
def test_the_kept_contact_is_do_not_contact_when_either_contact_was(crm: Crm, marked: str) -> None:
    contacts = {
        role: crm.create_contact(
            {"kind": "person", "name": "Maria Ortega", "do_not_contact": role == marked}
        )
        for role in ["kept", "absorbed"]
    }

    crm.merge_contacts(contacts["kept"].id, contacts["absorbed"].id)

    assert crm.get_contact(contacts["kept"].id).fields["do_not_contact"] is True
