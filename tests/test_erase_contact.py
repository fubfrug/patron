"""Seam 1: staff erase a Contact through `Crm` to honor a request to be forgotten."""

from __future__ import annotations

import pytest

from patron.core.crm import ContactNotFoundError, Crm
from patron.core.permissions import PermissionDeniedError

ERASE = "core:contact.erase"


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


def test_an_erased_contact_can_still_be_merged_into_another(eraser_crm: Crm) -> None:
    kept = eraser_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    erased = eraser_crm.create_contact({"kind": "person", "name": "María Ortega"})
    eraser_crm.erase_contact(erased.id)

    eraser_crm.merge_contacts(kept.id, erased.id)

    events = [entry.event_type for entry in eraser_crm.contact_history(kept.id)]
    assert "contact_erasure.created" in events
    assert eraser_crm.get_contact(kept.id).fields["do_not_contact"] is True
