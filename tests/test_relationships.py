"""Seam 1: staff record relationships between Contacts through `Crm`."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import ContactNotFoundError, Crm, NotFoundError
from patron.core.permissions import CONTACT_READ, CONTACT_WRITE, PermissionDeniedError


def related(crm: Crm, contact_id: int) -> list[tuple[str, str]]:
    return [(link.label, link.contact.heading) for link in crm.contact_relationships(contact_id)]


def test_a_relationship_shows_on_both_contacts(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})

    crm.add_relationship(maria.id, "employer", council.id)

    assert related(crm, maria.id) == [("Employer", "Tarrant Labor Council")]
    assert related(crm, council.id) == [("Employee", "Maria Ortega")]


def test_a_spouse_reads_as_spouse_from_both_sides(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})

    crm.add_relationship(maria.id, "spouse", luis.id)

    assert related(crm, maria.id) == [("Spouse", "Luis Ortega")]
    assert related(crm, luis.id) == [("Spouse", "Maria Ortega")]


def test_a_contacts_relationships_are_sorted_by_label_then_name(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    others = {
        name: crm.create_contact({"kind": "person", "name": name})
        for name in ["Luis Ortega", "Ana Ortega", "Ben Ortega"]
    }
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})

    crm.add_relationship(maria.id, "spouse", others["Luis Ortega"].id)
    crm.add_relationship(others["Ben Ortega"].id, "household", maria.id)
    crm.add_relationship(maria.id, "household", others["Ana Ortega"].id)
    crm.add_relationship(maria.id, "employer", council.id)

    assert related(crm, maria.id) == [
        ("Employer", "Tarrant Labor Council"),
        ("Household member", "Ana Ortega"),
        ("Household member", "Ben Ortega"),
        ("Spouse", "Luis Ortega"),
    ]


def test_the_same_relationship_in_either_direction_is_refused(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_relationship(maria.id, "spouse", luis.id)

    with pytest.raises(ValidationError, match="already have this relationship"):
        crm.add_relationship(maria.id, "spouse", luis.id)
    with pytest.raises(ValidationError, match="already have this relationship"):
        crm.add_relationship(luis.id, "spouse", maria.id)

    assert related(crm, maria.id) == [("Spouse", "Luis Ortega")]


def test_two_contacts_can_have_relationships_of_different_kinds(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})

    crm.add_relationship(maria.id, "spouse", luis.id)
    crm.add_relationship(maria.id, "household", luis.id)

    assert related(crm, luis.id) == [
        ("Household member", "Maria Ortega"),
        ("Spouse", "Maria Ortega"),
    ]


def test_a_relationship_with_itself_is_refused(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(ValidationError, match="with itself"):
        crm.add_relationship(maria.id, "spouse", maria.id)


def test_an_unknown_kind_is_refused(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})

    with pytest.raises(ValidationError) as refusal:
        crm.add_relationship(maria.id, "nemesis", luis.id)

    assert "kind" in refusal.value.message_dict


def test_a_relationship_with_a_missing_contact_is_not_found(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(ContactNotFoundError):
        crm.add_relationship(maria.id, "spouse", 999_999)
    with pytest.raises(ContactNotFoundError):
        crm.add_relationship(999_999, "spouse", maria.id)


def test_a_removed_relationship_is_gone_from_both_contacts(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_relationship(maria.id, "spouse", luis.id)
    [link] = crm.contact_relationships(luis.id)

    crm.remove_relationship(maria.id, link.relationship_id)

    assert crm.contact_relationships(maria.id) == []
    assert crm.contact_relationships(luis.id) == []
    with pytest.raises(NotFoundError):
        crm.remove_relationship(maria.id, link.relationship_id)


def test_recording_and_removing_a_relationship_is_audited(crm: Crm, staff_user: User) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})

    crm.add_relationship(maria.id, "employer", council.id)
    [link] = crm.contact_relationships(maria.id)
    crm.remove_relationship(maria.id, link.relationship_id)

    _, recorded, removed = crm.contact_history(maria.id)
    assert recorded.event_type == "relationship.created"
    assert recorded.actor == f"user:{staff_user.pk}"
    assert recorded.changes["kind"] == {"old": None, "new": "employer"}
    assert recorded.changes["related_contact_id"] == {"old": None, "new": council.id}
    assert removed.event_type == "relationship.deleted"


def test_relationships_need_the_contact_permissions(admin_crm: Crm, crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_relationship(maria.id, "spouse", luis.id)
    [link] = crm.contact_relationships(maria.id)
    reader_role = admin_crm.create_role("Reader", [CONTACT_READ])
    reader = User.objects.create_user(username="reader")
    admin_crm.create_group("Readers", role_ids=[reader_role.id], member_ids=[reader.id])
    outsider = User.objects.create_user(username="outsider")

    with pytest.raises(PermissionDeniedError, match=CONTACT_WRITE):
        Crm(reader).add_relationship(maria.id, "household", luis.id)
    with pytest.raises(PermissionDeniedError, match=CONTACT_WRITE):
        Crm(reader).remove_relationship(maria.id, link.relationship_id)
    with pytest.raises(PermissionDeniedError, match=CONTACT_READ):
        Crm(outsider).contact_relationships(maria.id)
    assert related(Crm(reader), luis.id) == [("Spouse", "Maria Ortega")]


def test_a_relationship_is_removed_only_through_a_contact_it_links(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    bob = crm.create_contact({"kind": "person", "name": "Bob Smith"})
    crm.add_relationship(maria.id, "spouse", luis.id)
    [link] = crm.contact_relationships(maria.id)

    with pytest.raises(NotFoundError):
        crm.remove_relationship(bob.id, link.relationship_id)

    assert related(crm, luis.id) == [("Spouse", "Maria Ortega")]
