"""Grouping hand-entered Donations into Deposit batches, to match them to bank deposits.

These tests check results only through Commands and `Crm`, never by querying the Donations
tables, so they can rerun over HTTP in phase 4.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.core.record_lookup import NotFoundError
from patron.donations.commands import ContactDonations, RecordDonation
from patron.donations.deposit_batch_commands import (
    AddToDepositBatch,
    CreateDepositBatch,
    DepositBatchDonations,
    DepositBatches,
    RemoveFromDepositBatch,
    UnbatchedDonations,
)
from patron.donations.refunds_and_voids import RecordRefund, VoidDonation

DEPOSIT_DATE = date(2026, 3, 6)


@pytest.fixture
def donor_id(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


def _record(crm: Crm, donor_id: int, amount: str, accepted: date = date(2026, 3, 2)) -> int:
    return crm.perform(RecordDonation(donor_id, accepted, Decimal(amount), "cash")).id


def test_a_clerk_creates_an_empty_deposit_batch(clerk_crm: Crm) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))

    assert batch.deposit_date == DEPOSIT_DATE
    assert batch.total == Decimal("0.00")
    assert batch.donation_count == 0
    assert clerk_crm.perform(DepositBatches()) == [batch]


def test_a_batch_totals_the_donations_added_to_it(clerk_crm: Crm, donor_id: int) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    first = _record(clerk_crm, donor_id, "250.00")
    second = _record(clerk_crm, donor_id, "20.50")
    _record(clerk_crm, donor_id, "75.00")

    updated = clerk_crm.perform(AddToDepositBatch(batch.id, (first, second)))

    assert updated.total == Decimal("270.50")
    assert updated.total_shown == "$270.50"
    assert updated.donation_count == 2
    assert clerk_crm.perform(DepositBatches()) == [updated]
    batched = clerk_crm.perform(DepositBatchDonations(batch.id))
    assert {donation.id for donation in batched} == {first, second}
    assert {donation.deposit_batch_id for donation in batched} == {batch.id}


def test_unbatched_donations_leave_a_donation_once_it_is_batched(
    clerk_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    batched = _record(clerk_crm, donor_id, "250.00")
    waiting = _record(clerk_crm, donor_id, "20.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (batched,)))

    unbatched = clerk_crm.perform(UnbatchedDonations(accepted_by=DEPOSIT_DATE))

    assert [donation.id for donation in unbatched] == [waiting]


def test_unbatched_donations_leave_out_donations_accepted_after_the_deposit(
    clerk_crm: Crm, donor_id: int
) -> None:
    on_the_day = _record(clerk_crm, donor_id, "10", accepted=DEPOSIT_DATE)
    _record(clerk_crm, donor_id, "10", accepted=date(2026, 3, 7))

    unbatched = clerk_crm.perform(UnbatchedDonations(accepted_by=DEPOSIT_DATE))

    assert [donation.id for donation in unbatched] == [on_the_day]


def test_a_donation_in_one_batch_cannot_join_another(clerk_crm: Crm, donor_id: int) -> None:
    first_batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    second_batch = clerk_crm.perform(CreateDepositBatch(date(2026, 3, 9)))
    donation = _record(clerk_crm, donor_id, "250.00")
    clerk_crm.perform(AddToDepositBatch(first_batch.id, (donation,)))

    with pytest.raises(ValidationError, match="already in a Deposit batch"):
        clerk_crm.perform(AddToDepositBatch(second_batch.id, (donation,)))

    assert clerk_crm.perform(DepositBatchDonations(second_batch.id)) == []
    [still_batched] = clerk_crm.perform(ContactDonations(donor_id))
    assert still_batched.deposit_batch_id == first_batch.id


def test_a_refused_add_adds_none_of_the_donations(clerk_crm: Crm, donor_id: int) -> None:
    first_batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    second_batch = clerk_crm.perform(CreateDepositBatch(date(2026, 3, 9)))
    free = _record(clerk_crm, donor_id, "20.00")
    taken = _record(clerk_crm, donor_id, "250.00")
    clerk_crm.perform(AddToDepositBatch(first_batch.id, (taken,)))

    with pytest.raises(ValidationError):
        clerk_crm.perform(AddToDepositBatch(second_batch.id, (free, taken)))

    assert clerk_crm.perform(DepositBatchDonations(second_batch.id)) == []


def test_a_donation_accepted_after_the_deposit_cannot_join_it(
    clerk_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    on_the_day = _record(clerk_crm, donor_id, "20.00", accepted=DEPOSIT_DATE)
    too_late = _record(clerk_crm, donor_id, "100.00", accepted=date(2026, 3, 7))

    with pytest.raises(ValidationError, match="accepted after the deposit"):
        clerk_crm.perform(AddToDepositBatch(batch.id, (on_the_day, too_late)))

    assert clerk_crm.perform(DepositBatchDonations(batch.id)) == []


def test_adding_a_donation_already_in_the_batch_changes_nothing(
    clerk_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "250.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (donation,)))

    again = clerk_crm.perform(AddToDepositBatch(batch.id, (donation,)))

    assert again.total == Decimal("250.00")
    assert again.donation_count == 1


def test_adding_no_donations_is_refused(clerk_crm: Crm) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))

    with pytest.raises(ValidationError, match="Choose at least one Donation"):
        clerk_crm.perform(AddToDepositBatch(batch.id, ()))


def test_adding_a_missing_donation_is_refused(clerk_crm: Crm) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))

    with pytest.raises(NotFoundError):
        clerk_crm.perform(AddToDepositBatch(batch.id, (999_999,)))


def test_adding_to_a_missing_batch_is_refused(clerk_crm: Crm, donor_id: int) -> None:
    donation = _record(clerk_crm, donor_id, "250.00")

    with pytest.raises(NotFoundError):
        clerk_crm.perform(AddToDepositBatch(999_999, (donation,)))

    [unchanged] = clerk_crm.perform(ContactDonations(donor_id))
    assert unchanged.deposit_batch_id is None


def test_a_donation_removed_from_a_batch_leaves_its_total(clerk_crm: Crm, donor_id: int) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    kept = _record(clerk_crm, donor_id, "250.00")
    removed = _record(clerk_crm, donor_id, "20.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (kept, removed)))

    updated = clerk_crm.perform(RemoveFromDepositBatch(batch.id, removed))

    assert updated.total == Decimal("250.00")
    unbatched = clerk_crm.perform(UnbatchedDonations(accepted_by=DEPOSIT_DATE))
    assert [donation.id for donation in unbatched] == [removed]


def test_removing_a_donation_that_is_not_in_the_batch_is_refused(
    clerk_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "250.00")

    with pytest.raises(NotFoundError):
        clerk_crm.perform(RemoveFromDepositBatch(batch.id, donation))


def test_batches_are_listed_newest_deposit_first(clerk_crm: Crm) -> None:
    for day in (6, 20, 13):
        clerk_crm.perform(CreateDepositBatch(date(2026, 3, day)))

    batches = clerk_crm.perform(DepositBatches())

    assert [batch.deposit_date.day for batch in batches] == [20, 13, 6]


def test_a_comptroller_reads_batches_but_cannot_change_them(
    clerk_crm: Crm, comptroller_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "250.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (donation,)))

    [seen] = comptroller_crm.perform(DepositBatches())
    assert seen.total == Decimal("250.00")
    assert [found.id for found in comptroller_crm.perform(DepositBatchDonations(batch.id))] == [
        donation
    ]
    with pytest.raises(PermissionDeniedError):
        comptroller_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    with pytest.raises(PermissionDeniedError):
        comptroller_crm.perform(RemoveFromDepositBatch(batch.id, donation))


def test_staff_without_the_donations_permissions_cannot_read_batches(crm: Crm) -> None:
    with pytest.raises(PermissionDeniedError):
        crm.perform(DepositBatches())


def test_batch_changes_are_audited(clerk_crm: Crm, donor_id: int) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "250.00")

    clerk_crm.perform(AddToDepositBatch(batch.id, (donation,)))

    donation_events = [
        entry.event_type
        for entry in clerk_crm.contact_history(donor_id)
        if entry.event_type.startswith("donation.")
    ]
    assert donation_events == ["donation.created", "donation.updated"]


def test_a_refund_is_not_offered_and_cannot_join_a_batch(clerk_crm: Crm, donor_id: int) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "100.00")
    refund = clerk_crm.perform(RecordRefund(donation, date(2026, 3, 4), Decimal("40.00"))).id

    unbatched = clerk_crm.perform(UnbatchedDonations(accepted_by=DEPOSIT_DATE))
    assert [entry.id for entry in unbatched] == [donation]
    with pytest.raises(ValidationError, match="not a refund"):
        clerk_crm.perform(AddToDepositBatch(batch.id, (donation, refund)))

    assert clerk_crm.perform(DepositBatchDonations(batch.id)) == []


def test_a_voided_donation_is_not_offered_and_cannot_join_a_batch(
    clerk_crm: Crm, comptroller_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    voided = _record(clerk_crm, donor_id, "100.00")
    comptroller_crm.perform(VoidDonation(voided, "Entered twice."))

    assert clerk_crm.perform(UnbatchedDonations(accepted_by=DEPOSIT_DATE)) == []
    with pytest.raises(ValidationError, match="voided"):
        clerk_crm.perform(AddToDepositBatch(batch.id, (voided,)))


def test_a_donation_voided_in_a_batch_stays_listed_but_leaves_the_total(
    clerk_crm: Crm, comptroller_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    kept = _record(clerk_crm, donor_id, "250.00")
    voided = _record(clerk_crm, donor_id, "100.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (kept, voided)))

    comptroller_crm.perform(VoidDonation(voided, "Entered twice."))

    [after] = clerk_crm.perform(DepositBatches())
    assert after.total == Decimal("250.00")
    assert after.donation_count == 1
    listed = clerk_crm.perform(DepositBatchDonations(batch.id))
    assert [(entry.id, entry.voided) for entry in listed] == [(kept, False), (voided, True)]


@pytest.mark.parametrize("kind", ["refund", "chargeback"])
def test_a_refund_of_a_batched_donation_leaves_the_batch_as_deposited(
    clerk_crm: Crm, donor_id: int, kind: str
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "100.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (donation,)))

    refund = clerk_crm.perform(RecordRefund(donation, date(2026, 3, 9), Decimal("40.00"), kind))

    assert refund.deposit_batch_id is None
    [after] = clerk_crm.perform(DepositBatches())
    assert (after.total, after.donation_count) == (Decimal("100.00"), 1)
    assert [entry.id for entry in clerk_crm.perform(DepositBatchDonations(batch.id))] == [donation]


def test_a_chargeback_cannot_join_a_batch(clerk_crm: Crm, donor_id: int) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    donation = _record(clerk_crm, donor_id, "100.00")
    chargeback = clerk_crm.perform(
        RecordRefund(donation, date(2026, 3, 4), Decimal("100.00"), "chargeback")
    ).id

    with pytest.raises(ValidationError, match="not a refund"):
        clerk_crm.perform(AddToDepositBatch(batch.id, (chargeback,)))

    assert clerk_crm.perform(DepositBatchDonations(batch.id)) == []


def test_a_batch_whose_donations_are_all_voided_totals_zero(
    clerk_crm: Crm, comptroller_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    first = _record(clerk_crm, donor_id, "250.00")
    second = _record(clerk_crm, donor_id, "100.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (first, second)))

    for voided in (first, second):
        comptroller_crm.perform(VoidDonation(voided, "Entered twice."))

    [after] = clerk_crm.perform(DepositBatches())
    assert (after.total, after.donation_count) == (Decimal("0.00"), 0)
    assert len(clerk_crm.perform(DepositBatchDonations(batch.id))) == 2


def test_a_voided_donation_taken_out_of_a_batch_cannot_go_back(
    clerk_crm: Crm, comptroller_crm: Crm, donor_id: int
) -> None:
    batch = clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE))
    voided = _record(clerk_crm, donor_id, "100.00")
    clerk_crm.perform(AddToDepositBatch(batch.id, (voided,)))
    comptroller_crm.perform(VoidDonation(voided, "Entered twice."))

    clerk_crm.perform(RemoveFromDepositBatch(batch.id, voided))

    with pytest.raises(ValidationError, match="voided"):
        clerk_crm.perform(AddToDepositBatch(batch.id, (voided,)))
    assert clerk_crm.perform(DepositBatchDonations(batch.id)) == []
