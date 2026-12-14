"""Seam 1: staff add dated notes to a Contact through `Crm`, and a new note changes no other."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.utils import timezone

from patron.core.crm import ContactNotFoundError, Crm
from patron.core.permissions import PermissionDeniedError


def test_a_note_shows_its_author_and_when_it_was_written(crm: Crm, staff_user: User) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    before = timezone.now()

    crm.add_note(contact.id, "Loves talking about manatees")

    [note] = crm.get_contact(contact.id).notes
    assert note.text == "Loves talking about manatees"
    assert note.author == staff_user
    assert before <= note.written_at <= timezone.now()


def test_adding_a_note_leaves_every_earlier_note_unchanged(crm: Crm, admin_crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    first = crm.add_note(contact.id, "Loves talking about manatees")
    second = admin_crm.add_note(contact.id, "Prefers a call after 5 p.m.")
    history_before = crm.contact_history(contact.id)

    third = crm.add_note(contact.id, "Asked about the spring gala")

    notes = crm.get_contact(contact.id).notes
    assert [note.id for note in notes] == [third.id, second.id, first.id]
    oldest = notes[-1]
    assert (oldest.text, oldest.author, oldest.written_at) == (
        first.text,
        first.author,
        first.written_at,
    )
    [new_entry] = crm.contact_history(contact.id)[len(history_before) :]
    assert new_entry.event_type == "note.created"
    assert new_entry.changes["text"]["new"] == "Asked about the spring gala"


def test_an_empty_note_is_refused(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(ValidationError) as refusal:
        crm.add_note(contact.id, "")

    assert "text" in refusal.value.message_dict
    assert crm.get_contact(contact.id).notes == ()


def test_a_note_for_a_missing_contact_is_not_found(crm: Crm) -> None:
    with pytest.raises(ContactNotFoundError):
        crm.add_note(999_999, "Nobody here")


def test_a_new_contact_gets_its_first_note_in_the_same_save(crm: Crm, staff_user: User) -> None:
    check = crm.create_contact_after_check(
        {"kind": "person", "name": "Maria Ortega"}, first_note="Met at the block walk"
    )

    assert check.contact is not None
    [note] = check.contact.notes
    assert note.text == "Met at the block walk"
    assert note.author == staff_user


def test_a_refused_first_note_leaves_no_new_contact(volunteer_user: User, crm: Crm) -> None:
    volunteer_crm = Crm(volunteer_user)

    with pytest.raises(PermissionDeniedError):
        volunteer_crm.create_contact_after_check(
            {"kind": "person", "name": "Maria Ortega"},
            first_note="Avoid mentioning her ex-spouse",
            note_sensitive=True,
        )

    assert crm.search_contacts("Maria Ortega") == []
