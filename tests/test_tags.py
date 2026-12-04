"""Seam 1: staff add and remove tags on a Contact through `Crm`."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import ContactNotFoundError, Crm
from patron.core.permissions import CONTACT_READ, CONTACT_WRITE, PermissionDeniedError


def test_a_tag_added_to_a_contact_reads_back(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    crm.add_tag(contact.id, "Precinct chair")

    assert crm.contact_tags(contact.id) == ["Precinct chair"]


def test_a_removed_tag_is_gone_and_the_others_stay(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    crm.add_tag(contact.id, "Precinct chair")
    crm.add_tag(contact.id, "Donor")

    crm.remove_tag(contact.id, "precinct chair")

    assert crm.contact_tags(contact.id) == ["Donor"]


def test_adding_a_tag_the_contact_already_has_changes_nothing(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    first = crm.add_tag(contact.id, "Donor")

    again = crm.add_tag(contact.id, " donor ")

    assert again.id == first.id
    assert crm.contact_tags(contact.id) == ["Donor"]
    assert len(crm.contact_history(contact.id)) == 2


def test_a_blank_tag_is_refused(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(ValidationError) as refusal:
        crm.add_tag(contact.id, "   ")

    assert "name" in refusal.value.message_dict
    assert crm.contact_tags(contact.id) == []


def test_adding_and_removing_a_tag_is_in_the_contacts_audit_trail(
    crm: Crm, staff_user: User
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    crm.add_tag(contact.id, "Donor")
    crm.remove_tag(contact.id, "Donor")

    _, added, removed = crm.contact_history(contact.id)
    assert added.event_type == "contact_tag.created"
    assert added.actor == f"user:{staff_user.pk}"
    assert added.changes["name"] == {"old": None, "new": "Donor"}
    assert removed.event_type == "contact_tag.deleted"
    assert removed.changes["name"] == {"old": "Donor", "new": None}


def test_tags_on_a_missing_contact_are_not_found(crm: Crm) -> None:
    with pytest.raises(ContactNotFoundError):
        crm.add_tag(999_999, "Donor")
    with pytest.raises(ContactNotFoundError):
        crm.remove_tag(999_999, "Donor")


def test_tags_need_the_contact_permissions(admin_crm: Crm, crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    reader_role = admin_crm.create_role("Reader", [CONTACT_READ])
    reader = User.objects.create_user(username="reader")
    admin_crm.create_group("Readers", role_ids=[reader_role.id], member_ids=[reader.id])
    outsider = User.objects.create_user(username="outsider")

    with pytest.raises(PermissionDeniedError, match=CONTACT_WRITE):
        Crm(reader).add_tag(contact.id, "Donor")
    with pytest.raises(PermissionDeniedError, match=CONTACT_WRITE):
        Crm(reader).remove_tag(contact.id, "Donor")
    with pytest.raises(PermissionDeniedError, match=CONTACT_READ):
        Crm(outsider).contact_tags(contact.id)
