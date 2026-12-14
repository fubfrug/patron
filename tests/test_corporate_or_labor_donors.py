"""Marking a Donor as a Corporate or labor Donor through Donations Commands.

These tests check results only through Commands and `Crm`, never by querying the Donations
tables, so they can rerun over HTTP in phase 4.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.donations.commands import IsCorporateOrLaborDonor, MarkCorporateOrLaborDonor


@pytest.fixture
def acme(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "organization", "name": "Acme Corp"}).id


def test_a_donor_is_not_corporate_or_labor_until_marked(clerk_crm: Crm, acme: int) -> None:
    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is False


def test_a_clerk_marks_a_donor_as_corporate_or_labor(clerk_crm: Crm, acme: int) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True


def test_a_clerk_unmarks_a_donor(clerk_crm: Crm, acme: int) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=False))

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is False


def test_marking_twice_or_unmarking_an_unmarked_donor_changes_nothing(
    clerk_crm: Crm, acme: int
) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=False))
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True


def test_a_person_cannot_be_marked_because_the_mark_is_for_organizations(
    clerk_crm: Crm,
) -> None:
    jane = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id

    with pytest.raises(ValidationError, match="organization"):
        clerk_crm.perform(MarkCorporateOrLaborDonor(jane, marked=True))

    assert clerk_crm.perform(IsCorporateOrLaborDonor(jane)) is False


def test_a_comptroller_reads_the_mark_but_cannot_change_it(
    clerk_crm: Crm, comptroller_crm: Crm, acme: int
) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    with pytest.raises(PermissionDeniedError):
        comptroller_crm.perform(MarkCorporateOrLaborDonor(acme, marked=False))

    assert comptroller_crm.perform(IsCorporateOrLaborDonor(acme)) is True


def test_a_reader_without_donations_permissions_cannot_read_the_mark(
    crm: Crm, clerk_crm: Crm, acme: int
) -> None:
    with pytest.raises(PermissionDeniedError):
        crm.perform(IsCorporateOrLaborDonor(acme))


def test_marking_and_unmarking_are_audited_with_who_did_it(
    clerk_crm: Crm, clerk_user: User, comptroller_crm: Crm, acme: int
) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=False))

    entries = [
        (entry.event_type, entry.actor)
        for entry in comptroller_crm.contact_history(acme)
        if entry.event_type.startswith("corporate_or_labor_donor.")
    ]
    clerk = f"user:{clerk_user.pk}"
    assert sorted(entries) == [
        ("corporate_or_labor_donor.created", clerk),
        ("corporate_or_labor_donor.deleted", clerk),
    ]


def test_a_merge_keeps_the_mark_of_the_absorbed_contact(clerk_crm: Crm, acme: int) -> None:
    duplicate = clerk_crm.create_contact({"kind": "organization", "name": "Acme Corporation"})
    clerk_crm.perform(MarkCorporateOrLaborDonor(duplicate.id, marked=True))

    clerk_crm.merge_contacts(acme, duplicate.id)

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True


def test_a_merge_of_two_marked_contacts_leaves_the_kept_contact_marked(
    clerk_crm: Crm, acme: int
) -> None:
    duplicate = clerk_crm.create_contact({"kind": "organization", "name": "Acme Corporation"})
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))
    clerk_crm.perform(MarkCorporateOrLaborDonor(duplicate.id, marked=True))

    clerk_crm.merge_contacts(acme, duplicate.id)

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True
    assert clerk_crm.perform(IsCorporateOrLaborDonor(duplicate.id)) is True


def test_an_erasure_keeps_the_mark(clerk_crm: Crm, eraser_crm: Crm, acme: int) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    eraser_crm.erase_contact(acme)

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True
