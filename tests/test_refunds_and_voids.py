"""Refunds, chargebacks, and voids, through Donations Commands.

A refund or chargeback is a negative entry linked to its original Donation, and a void marks a
Donation with a reason. Neither edits the original's money, and nothing deletes a Donation.
These tests check results only through Commands and `Crm`, so they can rerun over HTTP in
phase 4.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import ProgrammingError, connection

from patron.core.audit_actor import audited_transaction
from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.donations.commands import (
    ContactDonations,
    DonationNotFoundError,
    DonationRecord,
    RecordDonation,
)
from patron.donations.refunds_and_voids import (
    RecordRefund,
    VoidDonation,
)


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def check(clerk_crm: Crm, jane: int) -> DonationRecord:
    """A $250 check from Jane."""
    return clerk_crm.perform(
        RecordDonation(jane, date(2026, 3, 2), Decimal("250"), "check", "1042")
    )


def test_a_refund_is_a_negative_entry_linked_to_the_unchanged_original(
    clerk_crm: Crm, jane: int, check: DonationRecord
) -> None:
    refund = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("100")))

    assert refund.kind == "refund"
    assert refund.amount == Decimal("-100.00")
    assert refund.refund_of_id == check.id
    assert refund.donor_id == jane
    assert refund.date_accepted == date(2026, 4, 1)
    assert clerk_crm.perform(ContactDonations(jane)) == [refund, check]


def test_a_refund_cannot_exceed_the_original_amount(
    clerk_crm: Crm, jane: int, check: DonationRecord
) -> None:
    with pytest.raises(ValidationError, match=r"more than the \$250.00 left"):
        clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("250.01")))

    assert clerk_crm.perform(ContactDonations(jane)) == [check]


def test_refunds_together_cannot_exceed_the_original_amount(
    clerk_crm: Crm, jane: int, check: DonationRecord
) -> None:
    clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("200")))
    chargeback = clerk_crm.perform(
        RecordRefund(check.id, date(2026, 4, 2), Decimal("50"), kind="chargeback")
    )

    with pytest.raises(ValidationError, match=r"more than the \$0.00 left"):
        clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 3), Decimal("0.01")))

    assert chargeback.kind == "chargeback"
    assert chargeback.amount == Decimal("-50.00")
    assert len(clerk_crm.perform(ContactDonations(jane))) == 3


@pytest.mark.parametrize(("amount", "message"), [("0", "more than zero"), ("-5", "more than zero")])
def test_a_refund_of_nothing_is_refused(
    clerk_crm: Crm, jane: int, check: DonationRecord, amount: str, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal(amount)))

    assert clerk_crm.perform(ContactDonations(jane)) == [check]


def test_a_refund_cannot_itself_be_refunded(clerk_crm: Crm, check: DonationRecord) -> None:
    refund = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("10")))

    with pytest.raises(ValidationError, match="Only a Donation can be refunded"):
        clerk_crm.perform(RecordRefund(refund.id, date(2026, 4, 2), Decimal("5")))


def test_a_refund_of_a_missing_donation_is_refused(clerk_crm: Crm) -> None:
    with pytest.raises(DonationNotFoundError):
        clerk_crm.perform(RecordRefund(999_999, date(2026, 4, 1), Decimal("5")))


def test_recording_a_refund_needs_the_write_permission(
    comptroller_crm: Crm, check: DonationRecord
) -> None:
    with pytest.raises(PermissionDeniedError, match="donations:donation.write"):
        comptroller_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("5")))


def test_a_comptroller_voids_a_donation_with_a_reason_and_it_stays_visible(
    comptroller_crm: Crm, clerk_crm: Crm, jane: int, check: DonationRecord
) -> None:
    voided = comptroller_crm.perform(VoidDonation(check.id, "  Entered twice.  "))

    assert voided.void_reason == "Entered twice."
    assert voided.voided
    assert voided.amount == check.amount
    assert clerk_crm.perform(ContactDonations(jane)) == [voided]


@pytest.mark.parametrize("reason", ["", "   "])
def test_a_void_requires_a_reason(
    comptroller_crm: Crm, jane: int, check: DonationRecord, reason: str
) -> None:
    with pytest.raises(ValidationError, match="Enter the reason"):
        comptroller_crm.perform(VoidDonation(check.id, reason))

    assert comptroller_crm.perform(ContactDonations(jane)) == [check]


def test_a_clerk_cannot_void_a_donation(clerk_crm: Crm, check: DonationRecord) -> None:
    with pytest.raises(PermissionDeniedError, match="donations:donation.void"):
        clerk_crm.perform(VoidDonation(check.id, "Entered twice."))


def test_a_voided_donation_cannot_be_voided_again(
    comptroller_crm: Crm, jane: int, check: DonationRecord
) -> None:
    voided = comptroller_crm.perform(VoidDonation(check.id, "Entered twice."))

    with pytest.raises(ValidationError, match="already voided"):
        comptroller_crm.perform(VoidDonation(check.id, "Wrong Donor."))

    assert comptroller_crm.perform(ContactDonations(jane)) == [voided]


def test_a_voided_donation_cannot_be_refunded(
    clerk_crm: Crm, comptroller_crm: Crm, check: DonationRecord
) -> None:
    comptroller_crm.perform(VoidDonation(check.id, "Entered twice."))

    with pytest.raises(ValidationError, match="voided Donation can't be refunded"):
        clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("5")))


def test_a_donation_with_a_refund_cannot_be_voided_until_the_refund_is(
    clerk_crm: Crm, comptroller_crm: Crm, check: DonationRecord
) -> None:
    refund = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("10")))

    with pytest.raises(ValidationError, match="Void its refunds first"):
        comptroller_crm.perform(VoidDonation(check.id, "Entered twice."))

    comptroller_crm.perform(VoidDonation(refund.id, "Wrong amount."))
    assert comptroller_crm.perform(VoidDonation(check.id, "Entered twice.")).voided


def test_a_voided_refund_no_longer_counts_toward_the_limit(
    clerk_crm: Crm, comptroller_crm: Crm, check: DonationRecord
) -> None:
    mistake = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("250")))
    comptroller_crm.perform(VoidDonation(mistake.id, "Refunded the wrong check."))

    refund = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 2), Decimal("250")))

    assert refund.amount == Decimal("-250.00")


def test_no_path_deletes_a_donation(
    clerk_crm: Crm, clerk_user: User, jane: int, check: DonationRecord
) -> None:
    # The trigger stands behind every path, so the test goes around the Commands on purpose:
    # raw SQL, with an audit actor set so only the refusal can stop it.
    with (
        pytest.raises(ProgrammingError, match="never deleted"),
        audited_transaction(f"user:{clerk_user.pk}"),
        connection.cursor() as cursor,
    ):
        cursor.execute("DELETE FROM donations WHERE id = %s", [check.id])

    assert clerk_crm.perform(ContactDonations(jane)) == [check]


def test_an_admin_who_accepts_the_data_loss_can_still_remove_donations(
    admin_crm: Crm, check: DonationRecord
) -> None:
    # Removing a plugin is the one sanctioned way its rows go, with the retention warning first.
    admin_crm.remove_plugin("donations", accept_data_loss=True)

    statuses = {plugin.name: plugin.state for plugin in admin_crm.list_plugins()}
    assert statuses["donations"] == "not installed"


def test_removing_a_plugin_lets_no_later_delete_through(
    admin_crm: Crm, admin_user: User, check: DonationRecord
) -> None:
    admin_crm.remove_plugin("donations", accept_data_loss=True)
    admin_crm.install_plugin("donations")
    donor = admin_crm.create_contact({"kind": "person", "name": "Bob Smith"})
    [clerk] = [role for role in admin_crm.list_roles() if role.name == "Donations clerk"]
    admin_crm.create_group("Clerks", role_ids=[clerk.id], member_ids=[admin_user.id])
    cash = admin_crm.perform(RecordDonation(donor.id, date(2026, 5, 1), Decimal("5"), "cash"))

    with (
        pytest.raises(ProgrammingError, match="never deleted"),
        audited_transaction(f"user:{admin_user.pk}"),
        connection.cursor() as cursor,
    ):
        cursor.execute("DELETE FROM donations WHERE id = %s", [cash.id])


def test_a_refund_follows_its_donation_through_a_merge(
    clerk_crm: Crm, comptroller_crm: Crm, jane: int, check: DonationRecord
) -> None:
    refund = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("100")))
    kept = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})

    clerk_crm.merge_contacts(kept.id, jane)

    entries = clerk_crm.perform(ContactDonations(kept.id))
    assert [(entry.id, entry.donor_id) for entry in entries] == [
        (refund.id, kept.id),
        (check.id, kept.id),
    ]
    comptroller_crm.perform(VoidDonation(refund.id, "Wrong amount."))
    assert comptroller_crm.perform(VoidDonation(check.id, "Entered twice.")).voided
