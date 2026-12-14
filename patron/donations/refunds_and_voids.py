"""The Commands that correct a Donation without editing its money: refunds, chargebacks, voids.

A refund or chargeback is a new negative entry linked to its original Donation. A void marks
an entry, Donation or refund, with the reason it was a mistake. Each write locks the original
Donation's row, so two refunds at once cannot together give back more than it brought in.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.db.models import Sum

from patron.donations.commands import DONATION_WRITE, DonationRecord, find_entry
from patron.donations.models import Donation
from patron.donations.money import dollars
from patron.plugin_contract import Command, Crm

DONATION_VOID = "donations:donation.void"


def _refunded_so_far(original: Donation) -> Decimal:
    """Return how much the original's refunds and chargebacks gave back, leaving out voids."""
    live_refunds = original.refunds.filter(void_reason="")
    total = live_refunds.aggregate(total=Sum("amount"))["total"] or Decimal(0)
    return -total


@dataclass(frozen=True)
class RecordRefund(Command[DonationRecord]):
    """Give back some or all of a Donation, as a refund or a chargeback.

    `amount` is how much went back, as a positive number. The entry records it as a negative
    amount, on `refunded_on`, by the original's Payment method.
    """

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    donation_id: int
    refunded_on: date
    amount: Decimal
    kind: str = Donation.Kind.REFUND

    def validate(self, crm: Crm) -> None:
        self._refund(crm, lock=False)

    def handle(self, crm: Crm) -> DonationRecord:
        refund = self._refund(crm, lock=True)
        refund.save()
        return DonationRecord.from_donation(refund)

    def _refund(self, crm: Crm, *, lock: bool) -> Donation:
        """Return the refund, checked and unsaved."""
        if self.kind not in (Donation.Kind.REFUND, Donation.Kind.CHARGEBACK):
            raise ValidationError({"kind": "Choose refund or chargeback."})
        original = find_entry(crm, self.donation_id, lock=lock)
        if original.kind != Donation.Kind.DONATION:
            raise ValidationError("Only a Donation can be refunded, not a refund.")
        if original.void_reason:
            raise ValidationError("A voided Donation can't be refunded.")
        refund = Donation(
            kind=self.kind,
            refund_of=original,
            donor_id=original.donor_id,
            date_accepted=self.refunded_on,
            amount=-self.amount,
            payment_method=original.payment_method,
            entered_by=crm.actor,
        )
        refund.full_clean()
        left = original.amount - _refunded_so_far(original)
        if self.amount > left:
            raise ValidationError(
                {"amount": f"A refund can't be more than the {dollars(left)} left to refund."}
            )
        return refund


@dataclass(frozen=True)
class VoidDonation(Command[DonationRecord]):
    """Mark a Donation, refund, or chargeback as voided, with the reason.

    The entry keeps its money and stays in every list, marked as voided. A Donation with a
    refund that is not voided can't be voided: void the refunds first, so no refund is left
    pointing at money that never came in.
    """

    permission: ClassVar[str] = DONATION_VOID
    writes: ClassVar[bool] = True

    donation_id: int
    reason: str

    def validate(self, crm: Crm) -> None:
        self._check(find_entry(crm, self.donation_id, lock=False))

    def handle(self, crm: Crm) -> DonationRecord:
        entry = find_entry(crm, self.donation_id, lock=True)
        self._check(entry)
        entry.void_reason = self.reason.strip()
        entry.save(update_fields=["void_reason"])
        return DonationRecord.from_donation(entry)

    def _check(self, entry: Donation) -> None:
        if not self.reason.strip():
            raise ValidationError({"reason": "Enter the reason for the void."})
        if entry.void_reason:
            raise ValidationError("This entry is already voided.")
        if entry.refunds.filter(void_reason="").exists():
            raise ValidationError("This Donation has a refund. Void its refunds first.")
