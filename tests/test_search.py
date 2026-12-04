"""Seam 1: staff find Contacts with `Crm.search_contacts`."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User

from patron.core.contact_search import SEARCH_RESULT_LIMIT
from patron.core.crm import Crm
from patron.core.permissions import CONTACT_READ, PermissionDeniedError


@pytest.fixture
def maria(crm: Crm) -> int:
    contact = crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "preferred_name": "Mari",
            "email": "maria@example.org",
            "phone": "(817) 555-0100",
        }
    )
    crm.add_tag(contact.id, "Precinct chair")
    return contact.id


def found(crm: Crm, query: str) -> list[str]:
    return [contact.heading for contact in crm.search_contacts(query)]


@pytest.mark.parametrize("query", ["Maria Ortega", "ortega", "MARI", "Mari"])
def test_search_finds_a_contact_by_name_or_preferred_name(crm: Crm, maria: int, query: str) -> None:
    crm.create_contact({"kind": "person", "name": "Bob Smith"})

    assert found(crm, query) == ["Maria Ortega"]


@pytest.mark.parametrize("query", ["maria@example.org", "MARIA@EXAMPLE", "example.org"])
def test_search_finds_a_contact_by_email(crm: Crm, maria: int, query: str) -> None:
    crm.create_contact({"kind": "person", "name": "Bob Smith", "email": "bob@sample.net"})

    assert found(crm, query) == ["Maria Ortega"]


@pytest.mark.parametrize("query", ["817-555-0100", "8175550100", "(817) 555-0100", "555 0100"])
def test_search_finds_a_contact_by_phone_however_it_is_written(
    crm: Crm, maria: int, query: str
) -> None:
    crm.create_contact({"kind": "person", "name": "Bob Smith", "phone": "817-555-0199"})

    assert found(crm, query) == ["Maria Ortega"]


@pytest.mark.parametrize("query", ["Precinct chair", "precinct CHAIR"])
def test_search_finds_a_contact_by_tag(crm: Crm, maria: int, query: str) -> None:
    bob = crm.create_contact({"kind": "person", "name": "Bob Smith"})
    crm.add_tag(bob.id, "Precinct chair")
    crm.add_tag(bob.id, "Donor")
    crm.create_contact({"kind": "person", "name": "Ana Lopez"})

    assert found(crm, query) == ["Bob Smith", "Maria Ortega"]


@pytest.mark.parametrize(
    "query", ["Zelda", "nobody@example.org", "214-555-9999", "Treasurer", "", "   "]
)
def test_search_with_no_match_or_no_query_finds_nothing(crm: Crm, maria: int, query: str) -> None:
    assert found(crm, query) == []


def test_a_number_in_a_name_does_not_match_every_phone(crm: Crm, maria: int) -> None:
    crm.create_contact({"kind": "organization", "name": "Local 100"})

    assert found(crm, "Local 100") == ["Local 100"]


def test_a_contact_matching_several_ways_is_listed_once(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Donor Dan"})
    crm.add_tag(contact.id, "Donor")
    crm.add_tag(contact.id, "donor dan")

    assert found(crm, "donor dan") == ["Donor Dan"]


def test_search_needs_the_read_permission(crm: Crm, maria: int) -> None:
    outsider = User.objects.create_user(username="outsider")

    with pytest.raises(PermissionDeniedError, match=CONTACT_READ):
        Crm(outsider).search_contacts("Maria")


def test_search_returns_at_most_the_limit_in_name_order(crm: Crm) -> None:
    for number in range(SEARCH_RESULT_LIMIT + 1):
        crm.create_contact({"kind": "person", "name": f"Ortega {number:03d}"})

    names = found(crm, "ortega")

    assert len(names) == SEARCH_RESULT_LIMIT
    assert names[0] == "Ortega 000"
    assert names[-1] == f"Ortega {SEARCH_RESULT_LIMIT - 1:03d}"
