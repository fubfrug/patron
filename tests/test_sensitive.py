"""Seam 1: `Crm` leaves Sensitive notes and fields out for a reader without the Permission.

Hidden data is left out entirely, not blanked, so nothing hints at what is hidden.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError


@pytest.fixture
def volunteer_crm(volunteer_user: User) -> Crm:
    return Crm(volunteer_user)


def test_a_reader_without_the_permission_sees_no_sensitive_note(
    crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    standard = crm.add_note(contact.id, "Loves talking about manatees")
    crm.add_note(contact.id, "Avoid mentioning her ex-spouse", sensitive=True)

    assert [note.id for note in volunteer_crm.get_contact(contact.id).notes] == [standard.id]


def test_staff_read_sensitive_notes_through_the_staff_preset(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    crm.add_note(contact.id, "Avoid mentioning her ex-spouse", sensitive=True)

    [note] = crm.get_contact(contact.id).notes
    assert note.text == "Avoid mentioning her ex-spouse"
    assert note.is_sensitive is True


def test_a_writer_without_the_permission_cannot_add_a_sensitive_note(
    crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Maria Ortega"})

    with pytest.raises(PermissionDeniedError):
        volunteer_crm.add_note(contact.id, "Avoid mentioning her ex-spouse", sensitive=True)

    assert crm.get_contact(contact.id).notes == ()


MARIA = {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0142", "city": "Fort Worth"}


def test_a_reader_without_the_permission_gets_no_sensitive_field_at_all(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact(MARIA)

    admin_crm.set_field_sensitive("phone", sensitive=True)

    assert "phone" not in volunteer_crm.get_contact(contact.id).fields
    assert volunteer_crm.get_contact(contact.id).fields["city"] == "Fort Worth"
    assert crm.get_contact(contact.id).fields["phone"] == "817-555-0142"


def test_a_writer_without_the_permission_cannot_change_a_sensitive_field(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact(MARIA)
    admin_crm.set_field_sensitive("phone", sensitive=True)

    with pytest.raises(PermissionDeniedError, match="core:contact.read_sensitive"):
        volunteer_crm.update_contact(contact.id, {"city": "Arlington", "phone": "817-555-0000"})

    assert crm.get_contact(contact.id).fields["phone"] == "817-555-0142"
    assert crm.get_contact(contact.id).fields["city"] == "Fort Worth"


def test_a_writer_without_the_permission_cannot_create_a_contact_with_a_sensitive_field(
    admin_crm: Crm, volunteer_crm: Crm
) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)

    with pytest.raises(PermissionDeniedError, match="core:contact.read_sensitive"):
        volunteer_crm.create_contact(MARIA)


def test_a_writer_with_the_permission_changes_a_sensitive_field(admin_crm: Crm, crm: Crm) -> None:
    contact = crm.create_contact(MARIA)
    admin_crm.set_field_sensitive("phone", sensitive=True)

    crm.update_contact(contact.id, {"phone": "817-555-0000"})

    assert crm.get_contact(contact.id).fields["phone"] == "817-555-0000"


def test_history_leaves_out_sensitive_notes_and_fields(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact(MARIA)
    admin_crm.set_field_sensitive("phone", sensitive=True)
    crm.update_contact(contact.id, {"phone": "817-555-0000"})
    crm.update_contact(contact.id, {"phone": "817-555-0001", "city": "Arlington"})
    crm.add_note(contact.id, "Avoid mentioning her ex-spouse", sensitive=True)
    crm.add_note(contact.id, "Loves talking about manatees")

    created, city_update, standard_note = volunteer_crm.contact_history(contact.id)

    assert created.event_type == "contact.created"
    assert "phone" not in created.changes
    assert city_update.changes == {"city": {"old": "Fort Worth", "new": "Arlington"}}
    assert standard_note.changes["text"]["new"] == "Loves talking about manatees"
    assert len(crm.contact_history(contact.id)) == 5


def test_a_field_marked_standard_again_shows_again(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact(MARIA)
    admin_crm.set_field_sensitive("phone", sensitive=True)

    admin_crm.set_field_sensitive("phone", sensitive=False)

    assert volunteer_crm.get_contact(contact.id).fields["phone"] == "817-555-0142"


@pytest.mark.parametrize("field_name", ["id", "no_such_field"])
def test_only_a_contact_field_can_be_sensitive(admin_crm: Crm, field_name: str) -> None:
    with pytest.raises(ValidationError):
        admin_crm.set_field_sensitive(field_name, sensitive=True)


def test_marking_a_field_sensitive_needs_access_manage(crm: Crm) -> None:
    with pytest.raises(PermissionDeniedError, match="core:access.manage"):
        crm.set_field_sensitive("phone", sensitive=True)


def test_a_note_result_carries_no_hidden_contact_field(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact(MARIA)
    admin_crm.set_field_sensitive("phone", sensitive=True)

    added = volunteer_crm.add_note(contact.id, "Loves talking about manatees")
    [read] = volunteer_crm.get_contact(contact.id).notes

    assert not hasattr(added, "contact")
    assert not hasattr(read, "contact")


@pytest.mark.parametrize("field_name", ["name", "kind"])
def test_an_admin_can_mark_name_or_kind_sensitive(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm, field_name: str
) -> None:
    contact = crm.create_contact(MARIA)

    admin_crm.set_field_sensitive(field_name, sensitive=True)

    assert field_name not in volunteer_crm.get_contact(contact.id).fields
    assert crm.get_contact(contact.id).fields[field_name] == MARIA[field_name]
