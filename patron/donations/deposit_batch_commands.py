"""The Deposit batch Commands: group hand-entered Donations to match them to bank deposits.

A Donation is in at most one Deposit batch. Only a Donation that is not voided can join one:
a refund or chargeback is money going back, not money deposited. A Donation voided after it
joined stays in its batch, marked voided, but leaves the batch's total. Reading batches needs
the Permission to read Donations, and changing them needs the Permission to record Donations.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.db.models import Count, Q, QuerySet, Sum
from django.utils.formats import date_format

from patron.donations.commands import DONATION_READ, DONATION_WRITE, DonationRecord
from patron.donations.models import DepositBatch, Donation
from patron.donations.money import dollars
from patron.plugin_contract import Command, Crm, NotFoundError, find_record


class DepositBatchNotFoundError(NotFoundError):
    """No Deposit batch has the requested id."""


@dataclass(frozen=True)
class DepositBatchRecord:
    """One Deposit batch as a Command returns it, with the total to compare with the bank."""

    id: int
    deposit_date: date
    total: Decimal
    donation_count: int

    @property
    def total_shown(self) -> str:
        """The total as people read it, such as "$1,250.00"."""
        return dollars(self.total)


@dataclass(frozen=True)
class CreateDepositBatch(Command[DepositBatchRecord]):
    """Start an empty Deposit batch for a deposit made on `deposit_date`."""

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    deposit_date: date

    def handle(self, crm: Crm) -> DepositBatchRecord:
        batch = DepositBatch.objects.create(deposit_date=self.deposit_date)
        return _batch_record(batch.id)


@dataclass(frozen=True)
class AddToDepositBatch(Command[DepositBatchRecord]):
    """Add Donations to a Deposit batch, all of them or none.

    A Donation already in this batch stays. A refund, a voided Donation, a Donation in another
    batch, or one accepted after the deposit date refuses the whole add.
    """

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    batch_id: int
    donation_ids: tuple[int, ...]

    def validate(self, crm: Crm) -> None:
        if not self.donation_ids:
            raise ValidationError("Choose at least one Donation to add.")

    def handle(self, crm: Crm) -> DepositBatchRecord:
        batch = _find_batch(self.batch_id)
        # Locked, so two people can't put one Donation in two batches at once.
        donations = list(
            Donation.objects.select_for_update().filter(id__in=self.donation_ids).order_by("id")
        )
        if len(donations) != len(set(self.donation_ids)):
            raise NotFoundError("A Donation to add does not exist.")
        joinable = set(
            _may_join_a_batch().filter(id__in=self.donation_ids).values_list("id", flat=True)
        )
        for donation in donations:
            _refuse_if_it_cannot_join(donation, batch, joinable=donation.id in joinable)
        Donation.objects.filter(id__in=self.donation_ids, deposit_batch__isnull=True).update(
            deposit_batch=batch
        )
        return _batch_record(batch.id)


@dataclass(frozen=True)
class RemoveFromDepositBatch(Command[DepositBatchRecord]):
    """Take a Donation out of its Deposit batch, so it can join the right one."""

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    batch_id: int
    donation_id: int

    def handle(self, crm: Crm) -> DepositBatchRecord:
        removed = Donation.objects.filter(
            id=self.donation_id, deposit_batch_id=self.batch_id
        ).update(deposit_batch=None)
        if not removed:
            raise NotFoundError("That Donation is not in this Deposit batch.")
        return _batch_record(self.batch_id)


@dataclass(frozen=True)
class DepositBatches(Command[list[DepositBatchRecord]]):
    """List every Deposit batch, newest deposit first."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    def handle(self, crm: Crm) -> list[DepositBatchRecord]:
        batches = _batches_with_totals().order_by("-deposit_date", "-id")
        return [_record_of(batch) for batch in batches]


@dataclass(frozen=True)
class DepositBatchDetails(Command[DepositBatchRecord]):
    """Read one Deposit batch with its total."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    batch_id: int

    def handle(self, crm: Crm) -> DepositBatchRecord:
        return _batch_record(self.batch_id)


@dataclass(frozen=True)
class DepositBatchDonations(Command[list[DonationRecord]]):
    """List the Donations in a Deposit batch, oldest Date accepted first."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    batch_id: int

    def handle(self, crm: Crm) -> list[DonationRecord]:
        batch = _find_batch(self.batch_id)
        return _donation_records(
            Donation.objects.filter(deposit_batch=batch).order_by("date_accepted", "id")
        )


@dataclass(frozen=True)
class UnbatchedDonations(Command[list[DonationRecord]]):
    """List the Donations that may join a batch accepted by a date, newest first.

    A deposit can hold only Donations accepted on or before the day it went to the bank.
    """

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    accepted_by: date

    def handle(self, crm: Crm) -> list[DonationRecord]:
        donations = _may_join_a_batch().filter(
            deposit_batch__isnull=True, date_accepted__lte=self.accepted_by
        )
        return _donation_records(donations.order_by("-date_accepted", "-id"))


def _find_batch(batch_id: int) -> DepositBatch:
    """Return the batch with its total and count, from `_batches_with_totals`."""
    return find_record(_batches_with_totals(), batch_id, DepositBatchNotFoundError)


def _may_join_a_batch() -> QuerySet[Donation]:
    """Return the Donations that may join a batch: no refunds or chargebacks, none voided.

    This is the one statement of the rule. The picker lists from it, and the add refuses any
    Donation outside it.
    """
    return Donation.objects.filter(kind=Donation.Kind.DONATION, void_reason="")


def _refuse_if_it_cannot_join(donation: Donation, batch: DepositBatch, *, joinable: bool) -> None:
    """Refuse a Donation outside `_may_join_a_batch`, one in another batch, or one accepted
    after the deposit went to the bank."""
    described = (
        f"The {donation.get_kind_display().lower()} of {dollars(abs(donation.amount))} accepted"
        f" {date_format(donation.date_accepted, 'M j, Y')}"
    )
    if not joinable:
        raise ValidationError(f"{described} can't join a Deposit batch: {_why_not(donation)}.")
    if donation.deposit_batch_id not in (None, batch.id):
        raise ValidationError(f"{described} is already in a Deposit batch.")
    if donation.date_accepted > batch.deposit_date:
        raise ValidationError(f"{described} was accepted after the deposit, so it can't be in it.")


def _why_not(donation: Donation) -> str:
    """Explain why `_may_join_a_batch` leaves the Donation out."""
    if donation.kind != Donation.Kind.DONATION:
        return "only a Donation can, not a refund"
    return "it is voided"


def _batches_with_totals() -> QuerySet[DepositBatch]:
    """Return the batches with the total and count of their Donations that are not voided."""
    counted = Q(donations__void_reason="")
    return DepositBatch.objects.annotate(
        total=Sum("donations__amount", filter=counted, default=Decimal("0.00")),
        donation_count=Count("donations", filter=counted),
    )


def _batch_record(batch_id: int) -> DepositBatchRecord:
    return _record_of(_find_batch(batch_id))


def _record_of(batch: DepositBatch) -> DepositBatchRecord:
    """Return the record of a batch from `_batches_with_totals`."""
    return DepositBatchRecord(batch.id, batch.deposit_date, batch.total, batch.donation_count)


def _donation_records(donations: QuerySet[Donation]) -> list[DonationRecord]:
    return [
        DonationRecord.from_donation(donation)
        for donation in donations.select_related("entered_by")
    ]
