"""Seam 1: `Crm.find_or_suggest` recognizes an existing Contact or suggests a likely match."""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError

from patron.core.contact_matching import MatchOutcome
from patron.core.crm import Crm


def test_an_exact_email_match_returns_the_existing_contact(crm: Crm) -> None:
    maria = crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "email": "maria@example.org"}
    )

    result = crm.find_or_suggest(
        {"kind": "person", "name": "M. Ortega", "email": "  Maria@Example.ORG "}
    )

    assert result.outcome == MatchOutcome.MATCHED
    assert result.contact.id == maria.id


def suggested_pairs(crm: Crm) -> list[tuple[int, int]]:
    return [(match.contact.id, match.matched_contact.id) for match in crm.suggested_matches()]


def test_the_same_name_and_zip_creates_a_contact_and_suggests_the_existing_one(crm: Crm) -> None:
    maria = crm.create_contact({"kind": "person", "name": "Maria Ortega", "postal_code": "76104"})

    result = crm.find_or_suggest(
        {"kind": "person", "name": " maria  ortega", "postal_code": "76104-2231"}
    )

    assert result.outcome == MatchOutcome.SUGGESTED
    assert result.contact.id != maria.id
    assert suggested_pairs(crm) == [(result.contact.id, maria.id)]


def test_the_same_phone_creates_a_contact_and_suggests_the_existing_one(crm: Crm) -> None:
    maria = crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "(817) 555-0100"}
    )

    result = crm.find_or_suggest(
        {"kind": "person", "name": "Luis Ortega", "phone": "+1 817.555.0100"}
    )

    assert result.outcome == MatchOutcome.SUGGESTED
    assert suggested_pairs(crm) == [(result.contact.id, maria.id)]
    assert [match.reason for match in crm.suggested_matches()] == ["Same phone"]


def test_the_same_name_alone_is_neither_merged_nor_suggested(crm: Crm) -> None:
    first = crm.create_contact({"kind": "person", "name": "John Smith", "postal_code": "76104"})

    result = crm.find_or_suggest({"kind": "person", "name": "John Smith", "postal_code": "75201"})

    assert result.outcome == MatchOutcome.CREATED
    assert result.contact.id != first.id
    assert suggested_pairs(crm) == []


def test_blank_details_never_match_each_other(crm: Crm) -> None:
    crm.create_contact({"kind": "person", "name": "John Smith"})

    result = crm.find_or_suggest({"kind": "person", "name": "John Smith", "phone": "555"})

    assert result.outcome == MatchOutcome.CREATED
    assert suggested_pairs(crm) == []


def test_an_email_two_contacts_share_suggests_both_instead_of_matching(crm: Crm) -> None:
    first = crm.create_contact(
        {"kind": "person", "name": "Jane Smith", "email": "smiths@example.org"}
    )
    second = crm.create_contact(
        {"kind": "person", "name": "Bob Smith", "email": "smiths@example.org"}
    )

    result = crm.find_or_suggest(
        {"kind": "person", "name": "J. Smith", "email": "smiths@example.org"}
    )

    assert result.outcome == MatchOutcome.SUGGESTED
    assert suggested_pairs(crm) == [(result.contact.id, first.id), (result.contact.id, second.id)]


def test_details_that_match_by_email_are_still_validated(crm: Crm) -> None:
    crm.create_contact({"kind": "person", "name": "Maria Ortega", "email": "maria@example.org"})

    with pytest.raises(ValidationError):
        crm.find_or_suggest({"kind": "robot", "name": "Maria Ortega", "email": "maria@example.org"})


def test_a_new_email_is_stored_without_surrounding_spaces(crm: Crm) -> None:
    result = crm.find_or_suggest(
        {"kind": "person", "name": "Maria Ortega", "email": " maria@example.org\t"}
    )

    assert result.outcome == MatchOutcome.CREATED
    assert result.contact.fields["email"] == "maria@example.org"
