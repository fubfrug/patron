"""Recording a check or cash Donation through Donations Commands.

These tests check results only through Commands and `Crm`, never by querying the Donations
tables, so they can rerun over HTTP in phase 4.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.record_lookup import ContactNotFoundError
from patron.donations.commands import ContactDonations, RecordDonation


def test_a_clerk_records_a_check_donation_and_reads_it_back(
    clerk_crm: Crm, clerk_user: User
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})

    recorded = clerk_crm.perform(
        RecordDonation(
            donor_id=donor.id,
            date_accepted=date(2026, 3, 2),
            amount=Decimal("250.00"),
            payment_method="check",
            check_number="1042",
        )
    )

    [donation] = clerk_crm.perform(ContactDonations(donor.id))
    assert donation == recorded
    assert donation.donor_id == donor.id
    assert donation.date_accepted == date(2026, 3, 2)
    assert donation.amount == Decimal("250.00")
    assert donation.payment_method == "check"
    assert donation.check_number == "1042"
    assert donation.entered_by == clerk_user.username


def test_a_cash_donation_has_no_check_number(clerk_crm: Crm) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Bob Smith"})

    recorded = clerk_crm.perform(
        RecordDonation(donor.id, date(2026, 3, 2), Decimal("20"), payment_method="cash")
    )

    assert recorded.payment_method == "cash"
    assert recorded.check_number == ""


@pytest.mark.parametrize(
    ("amount", "payment_method", "check_number", "message"),
    [
        (Decimal("0"), "cash", "", "more than zero"),
        (Decimal("-5"), "cash", "", "more than zero"),
        (Decimal("1.005"), "cash", "", "decimal places"),
        (Decimal("10"), "check", "", "check number"),
        (Decimal("10"), "cash", "1042", "Only a check"),
        (Decimal("10"), "actblue", "", "check or cash"),
    ],
)
def test_a_donation_with_bad_details_is_refused_and_not_recorded(
    clerk_crm: Crm, amount: Decimal, payment_method: str, check_number: str, message: str
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})

    with pytest.raises(ValidationError, match=message):
        clerk_crm.perform(
            RecordDonation(donor.id, date(2026, 3, 2), amount, payment_method, check_number)
        )

    assert clerk_crm.perform(ContactDonations(donor.id)) == []


def test_donations_are_listed_newest_first(clerk_crm: Crm) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})
    for day in (5, 20, 12):
        clerk_crm.perform(RecordDonation(donor.id, date(2026, 1, day), Decimal("10"), "cash"))

    donations = clerk_crm.perform(ContactDonations(donor.id))

    assert [donation.date_accepted.day for donation in donations] == [20, 12, 5]


def test_a_donation_for_a_missing_contact_is_refused(clerk_crm: Crm) -> None:
    with pytest.raises(ContactNotFoundError):
        clerk_crm.perform(RecordDonation(999_999, date(2026, 3, 2), Decimal("10"), "cash"))
