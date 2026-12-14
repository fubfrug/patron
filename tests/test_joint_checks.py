"""Recording a joint check, such as one from "Jane & Bob Smith", split between two Donors.

Recording a joint check under one Donor is an ordinary `RecordDonation`. These tests check
results only through Commands and `Crm`, so they can rerun over HTTP in phase 4.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.core.plugin_handlers import register_merge_handler
from patron.donations.commands import ContactDonations, RecordJointCheck

ACCEPTED = date(2026, 3, 2)


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def bob(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Bob Smith"}).id


def _joint_check(jane: int, jane_amount: str, bob: int, bob_amount: str) -> RecordJointCheck:
    return RecordJointCheck(
        date_accepted=ACCEPTED,
        check_number="2210",
        check_amount=Decimal("500.00"),
        first_donor_id=jane,
        first_amount=Decimal(jane_amount),
        second_donor_id=bob,
        second_amount=Decimal(bob_amount),
    )


def test_a_joint_check_split_between_two_donors_records_a_donation_for_each(
    clerk_crm: Crm, jane: int, bob: int
) -> None:
    recorded = clerk_crm.perform(_joint_check(jane, "300.00", bob, "200.00"))

    [jane_donation] = clerk_crm.perform(ContactDonations(jane))
    [bob_donation] = clerk_crm.perform(ContactDonations(bob))
    assert recorded == [jane_donation, bob_donation]
    assert jane_donation.amount == Decimal("300.00")
    assert bob_donation.amount == Decimal("200.00")
    for donation in recorded:
        assert donation.payment_method == "check"
        assert donation.check_number == "2210"
        assert donation.date_accepted == ACCEPTED


@pytest.mark.parametrize(("jane_amount", "bob_amount"), [("300.00", "100.00"), ("300", "200.01")])
def test_a_split_that_does_not_add_up_to_the_check_is_refused(
    clerk_crm: Crm, jane: int, bob: int, jane_amount: str, bob_amount: str
) -> None:
    with pytest.raises(ValidationError, match=r"add up to .* the check is for \$500\.00"):
        clerk_crm.perform(_joint_check(jane, jane_amount, bob, bob_amount))

    assert clerk_crm.perform(ContactDonations(jane)) == []
    assert clerk_crm.perform(ContactDonations(bob)) == []


def test_a_split_with_a_zero_share_is_refused(clerk_crm: Crm, jane: int, bob: int) -> None:
    with pytest.raises(ValidationError, match="more than zero"):
        clerk_crm.perform(_joint_check(jane, "500.00", bob, "0"))

    assert clerk_crm.perform(ContactDonations(jane)) == []


def test_a_split_between_a_donor_and_themself_is_refused(clerk_crm: Crm, jane: int) -> None:
    with pytest.raises(ValidationError, match="two different Donors"):
        clerk_crm.perform(_joint_check(jane, "300.00", jane, "200.00"))

    assert clerk_crm.perform(ContactDonations(jane)) == []


def test_a_split_between_a_contact_and_its_merged_duplicate_is_refused(
    admin_crm: Crm, clerk_crm: Crm, jane: int, no_plugin_handlers: None
) -> None:
    # The duplicate has no Donations to move, so a merge handler that does nothing is enough.
    register_merge_handler("donations", lambda kept_id, absorbed_id: None)
    duplicate = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id
    admin_crm.merge_contacts(jane, duplicate)

    with pytest.raises(ValidationError, match="two different Donors"):
        clerk_crm.perform(_joint_check(jane, "300.00", duplicate, "200.00"))


def test_a_joint_check_without_its_check_number_is_refused(
    clerk_crm: Crm, jane: int, bob: int
) -> None:
    command = RecordJointCheck(
        ACCEPTED, "", Decimal("500"), jane, Decimal("300"), bob, Decimal("200")
    )

    with pytest.raises(ValidationError, match="check number"):
        clerk_crm.perform(command)


def test_staff_without_the_permission_cannot_record_a_joint_check(
    crm: Crm, jane: int, bob: int
) -> None:
    with pytest.raises(PermissionDeniedError):
        crm.perform(_joint_check(jane, "300.00", bob, "200.00"))
