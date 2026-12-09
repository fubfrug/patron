"""Seam 1: staff create, read, and update Contacts through `Crm`."""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError

from patron.core.crm import ContactNotFoundError, Crm


def test_a_created_person_contact_reads_back_with_every_field(crm: Crm) -> None:
    created = crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "preferred_name": "Mari",
            "form_of_address": "Judge Ortega",
            "email": "maria@example.org",
            "phone": "817-555-0100",
            "street_address": "100 Main St",
            "city": "Fort Worth",
            "state": "TX",
            "postal_code": "76102",
            "preferred_contact_method": "phone",
            "do_not_contact": True,
        }
    )

    contact = crm.get_contact(created.id)

    assert contact.fields["kind"] == "person"
    assert contact.fields["name"] == "Maria Ortega"
    assert contact.fields["preferred_name"] == "Mari"
    assert contact.fields["form_of_address"] == "Judge Ortega"
    assert contact.fields["email"] == "maria@example.org"
    assert contact.fields["phone"] == "817-555-0100"
    assert contact.fields["street_address"] == "100 Main St"
    assert contact.fields["city"] == "Fort Worth"
    assert contact.fields["state"] == "TX"
    assert contact.fields["postal_code"] == "76102"
    assert contact.fields["preferred_contact_method"] == "phone"
    assert contact.fields["do_not_contact"] is True


def test_an_update_changes_only_the_fields_given(crm: Crm) -> None:
    created = crm.create_contact(
        {"kind": "person", "name": "Bob Smith", "email": "bob@example.org"}
    )

    crm.update_contact(created.id, {"preferred_name": "Bobby", "do_not_contact": True})

    contact = crm.get_contact(created.id)
    assert contact.fields["preferred_name"] == "Bobby"
    assert contact.fields["do_not_contact"] is True
    assert contact.fields["name"] == "Bob Smith"
    assert contact.fields["email"] == "bob@example.org"


def test_a_contact_with_an_invalid_email_is_refused(crm: Crm) -> None:
    with pytest.raises(ValidationError) as refusal:
        crm.create_contact({"kind": "person", "name": "Bob Smith", "email": "not an email"})

    assert "email" in refusal.value.message_dict


def test_a_contact_needs_a_name_and_a_kind(crm: Crm) -> None:
    with pytest.raises(ValidationError) as refusal:
        crm.create_contact({"kind": "household", "name": ""})

    assert set(refusal.value.message_dict) == {"kind", "name"}


def test_a_refused_update_changes_nothing(crm: Crm) -> None:
    created = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    with pytest.raises(ValidationError):
        crm.update_contact(created.id, {"preferred_name": "Bobby", "email": "not an email"})

    assert crm.get_contact(created.id).fields["preferred_name"] == ""
    assert len(crm.contact_history(created.id)) == 1


@pytest.mark.parametrize("field_name", ["id", "no_such_field"])
def test_an_update_to_a_field_that_staff_cannot_edit_is_refused(crm: Crm, field_name: str) -> None:
    created = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    with pytest.raises(ValidationError) as refusal:
        crm.update_contact(created.id, {field_name: 99})

    assert field_name in refusal.value.message_dict


def test_a_missing_contact_is_not_found(crm: Crm) -> None:
    with pytest.raises(ContactNotFoundError):
        crm.get_contact(999_999)
    with pytest.raises(ContactNotFoundError):
        crm.update_contact(999_999, {"name": "Nobody"})


def test_a_new_contact_with_a_field_that_staff_cannot_edit_is_refused(crm: Crm) -> None:
    with pytest.raises(ValidationError) as refusal:
        crm.create_contact({"kind": "person", "name": "Bob Smith", "id": 5})

    assert "id" in refusal.value.message_dict
