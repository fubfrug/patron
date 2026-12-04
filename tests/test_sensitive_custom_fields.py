"""Seam 1: a Sensitive custom field is hidden exactly like a core Sensitive field."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError

MARIA = {"kind": "person", "name": "Maria Ortega", "city": "Fort Worth"}


@pytest.fixture
def volunteer_crm(volunteer_user: User) -> Crm:
    return Crm(volunteer_user)


@pytest.fixture
def sensitive_precinct(admin_crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    admin_crm.set_field_sensitive("precinct", sensitive=True)


@pytest.mark.usefixtures("sensitive_precinct")
def test_a_reader_without_the_permission_gets_no_sensitive_custom_field(
    crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact({**MARIA, "precinct": "1043"})

    assert "precinct" not in volunteer_crm.get_contact(contact.id).fields
    assert crm.get_contact(contact.id).fields["precinct"] == "1043"


@pytest.mark.usefixtures("sensitive_precinct")
def test_a_writer_without_the_permission_cannot_set_a_sensitive_custom_field(
    crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact({**MARIA, "precinct": "1043"})

    with pytest.raises(PermissionDeniedError, match="core:contact.read_sensitive"):
        volunteer_crm.update_contact(contact.id, {"precinct": "2001"})
    with pytest.raises(PermissionDeniedError, match="core:contact.read_sensitive"):
        volunteer_crm.create_contact({**MARIA, "precinct": "2001"})

    assert "precinct" not in volunteer_crm.writable_contact_fields()
    assert crm.get_contact(contact.id).fields["precinct"] == "1043"


@pytest.mark.usefixtures("sensitive_precinct")
def test_the_history_leaves_out_sensitive_custom_values_and_keeps_standard_ones(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm
) -> None:
    admin_crm.add_custom_field("ward", "Ward")
    contact = crm.create_contact({**MARIA, "precinct": "1043", "ward": "3"})
    crm.update_contact(contact.id, {"precinct": "2001"})
    crm.update_contact(contact.id, {"precinct": "2002", "ward": "4"})

    created, ward_changed = volunteer_crm.contact_history(contact.id)

    assert created.changes["custom_values"] == {"old": None, "new": {"ward": "3"}}
    assert ward_changed.changes == {"custom_values": {"old": {"ward": "3"}, "new": {"ward": "4"}}}
    assert all("precinct" not in str(entry.changes) for entry in [created, ward_changed])


@pytest.mark.usefixtures("sensitive_precinct")
def test_a_contact_created_with_only_a_sensitive_custom_value_shows_no_custom_change(
    crm: Crm, volunteer_crm: Crm
) -> None:
    contact = crm.create_contact({**MARIA, "precinct": "1043"})

    [created] = volunteer_crm.contact_history(contact.id)

    assert "custom_values" not in created.changes
    assert created.changes["name"] == {"old": None, "new": "Maria Ortega"}


def test_marking_one_field_sensitive_leaves_the_other_sensitive_fields_alone(
    admin_crm: Crm,
) -> None:
    admin_crm.set_field_sensitive("email", sensitive=True)
    admin_crm.set_field_sensitive("phone", sensitive=True)
    admin_crm.set_field_sensitive("email", sensitive=False)

    sensitive = {field.name for field in admin_crm.field_settings() if field.is_sensitive}
    assert sensitive == {"phone"}
