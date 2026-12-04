"""Seam 1: search and Relationships never reveal a Sensitive field to a reader without it.

The volunteer may read and write Contacts but not Sensitive fields. Staff may read both.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User

from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm, RelatedContact


@pytest.fixture
def volunteer_crm(volunteer_user: User) -> Crm:
    return Crm(volunteer_user)


@pytest.fixture
def maria(crm: Crm) -> int:
    contact = crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "email": "maria@example.org",
            "phone": "817-555-0100",
        }
    )
    crm.add_tag(contact.id, "Precinct chair")
    return contact.id


@pytest.mark.parametrize(
    ("field_name", "query"), [("email", "maria@example.org"), ("phone", "8175550100")]
)
def test_search_does_not_match_a_sensitive_field_for_a_reader_without_it(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm, maria: int, field_name: str, query: str
) -> None:
    admin_crm.set_field_sensitive(field_name, sensitive=True)

    assert volunteer_crm.search_contacts(query) == []
    assert [contact.id for contact in crm.search_contacts(query)] == [maria]


def test_a_search_result_leaves_out_a_sensitive_field(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm, maria: int
) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)

    [for_volunteer] = volunteer_crm.search_contacts("Maria")
    [for_staff] = crm.search_contacts("Maria")

    assert "phone" not in for_volunteer.fields
    assert for_staff.fields["phone"] == "817-555-0100"


def test_a_sensitive_name_is_neither_matched_nor_shown_but_a_tag_still_finds_the_contact(
    admin_crm: Crm, volunteer_crm: Crm, maria: int
) -> None:
    admin_crm.set_field_sensitive("name", sensitive=True)

    assert volunteer_crm.search_contacts("Ortega") == []
    [found] = volunteer_crm.search_contacts("Precinct chair")
    assert found.heading == f"Contact {maria}"


def test_a_relationship_names_the_other_contact_only_as_the_reader_may_see_it(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm, maria: int
) -> None:
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_relationship(maria, "spouse", luis.id)
    admin_crm.set_field_sensitive("name", sensitive=True)

    [for_volunteer] = volunteer_crm.contact_relationships(luis.id)
    [for_staff] = crm.contact_relationships(luis.id)

    assert for_volunteer.contact.heading == f"Contact {maria}"
    assert "name" not in for_volunteer.contact.fields
    assert for_staff.contact.heading == "Maria Ortega"


def test_tag_and_relationship_history_is_standard_and_shows_to_every_reader(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm, maria: int
) -> None:
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega"})
    crm.add_relationship(maria, "spouse", luis.id)
    admin_crm.set_field_sensitive("phone", sensitive=True)

    events = [entry.event_type for entry in volunteer_crm.contact_history(maria)]

    assert events == ["contact.created", "contact_tag.created", "relationship.created"]


def test_adding_a_tag_returns_only_its_name(admin_crm: Crm, volunteer_crm: Crm, maria: int) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)

    added = volunteer_crm.add_tag(maria, "Volunteer")
    existing = volunteer_crm.add_tag(maria, "precinct CHAIR")

    assert added == "Volunteer"
    assert existing == "Precinct chair"


def test_adding_a_relationship_returns_the_other_contact_as_the_reader_may_see_it(
    admin_crm: Crm, crm: Crm, volunteer_crm: Crm, maria: int
) -> None:
    luis = crm.create_contact({"kind": "person", "name": "Luis Ortega", "phone": "817-555-0101"})
    admin_crm.set_field_sensitive("phone", sensitive=True)

    link = volunteer_crm.add_relationship(maria, "employer", luis.id)

    assert link == RelatedContact(
        link.relationship_id,
        "Employer",
        ContactRecord(id=luis.id, fields={"name": "Luis Ortega", "form_of_address": ""}, notes=()),
    )
