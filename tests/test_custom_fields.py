"""Seam 1: an Admin adds custom fields through `Crm`, and staff fill them in on a Contact."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.models import AuditEntry
from patron.core.permissions import PermissionDeniedError

MARIA = {"kind": "person", "name": "Maria Ortega"}


def test_staff_fill_in_a_custom_field_an_admin_added(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")

    contact = crm.create_contact({**MARIA, "precinct": "1043"})

    assert crm.get_contact(contact.id).fields["precinct"] == "1043"


def test_staff_change_and_clear_a_custom_value(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    contact = crm.create_contact({**MARIA, "precinct": "1043"})

    crm.update_contact(contact.id, {"precinct": "2001"})
    changed = crm.get_contact(contact.id).fields["precinct"]
    crm.update_contact(contact.id, {"precinct": ""})

    assert changed == "2001"
    assert crm.get_contact(contact.id).fields["precinct"] == ""
    assert crm.contact_history(contact.id)[-1].changes == {
        "custom_values": {"old": {"precinct": "2001"}, "new": {}}
    }


def test_staff_cannot_add_a_custom_field(crm: Crm) -> None:
    with pytest.raises(PermissionDeniedError, match="core:access.manage"):
        crm.add_custom_field("precinct", "Precinct")


@pytest.mark.parametrize(
    "name", ["phone", "notes", "custom_values", "id", "Precinct", "1st_precinct", "pre cinct", ""]
)
def test_a_custom_field_needs_a_new_lowercase_name(admin_crm: Crm, name: str) -> None:
    with pytest.raises(ValidationError):
        admin_crm.add_custom_field(name, "Precinct")


def test_a_custom_field_name_is_used_once(admin_crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")

    with pytest.raises(ValidationError):
        admin_crm.add_custom_field("precinct", "Voting precinct")


def test_a_field_nobody_added_is_refused(crm: Crm) -> None:
    with pytest.raises(ValidationError):
        crm.create_contact({**MARIA, "precinct": "1043"})


def test_a_custom_value_is_text_of_limited_length(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")

    with pytest.raises(ValidationError):
        crm.create_contact({**MARIA, "precinct": 1043})
    with pytest.raises(ValidationError):
        crm.create_contact({**MARIA, "precinct": "x" * 201})


def test_adding_a_custom_field_is_audited(admin_crm: Crm, admin_user: User) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")

    [entry] = AuditEntry.objects.filter(table_name="custom_fields")
    assert entry.event_type == "custom_field.created"
    assert entry.actor == f"user:{admin_user.pk}"
