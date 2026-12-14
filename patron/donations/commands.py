"""The Donations Commands: each operation Donations offers, run through `Crm.perform`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.db.models import QuerySet

from patron.donations.corporate_or_labor_donors import (
    is_corporate_or_labor_donor,
    may_be_marked,
    set_corporate_or_labor_mark,
)
from patron.donations.models import Donation
from patron.donations.money import dollars
from patron.plugin_contract import Command, Crm, NotFoundError, find_record

DONATION_READ = "donations:donation.read"
DONATION_WRITE = "donations:donation.write"


class DonationNotFoundError(NotFoundError):
    """No Donation the actor may read has the requested id."""


def find_entry(crm: Crm, entry_id: int, *, lock: bool) -> Donation:
    """Return the Donation, refund, or chargeback, locked until commit when `lock` is set.

    It reads the Donor through the `Crm`, so the actor needs the Permission to read Contacts.
    """
    entries: QuerySet[Donation] = Donation.objects.select_related("entered_by")
    if lock:
        entries = entries.select_for_update(of=("self",))
    entry = find_record(entries, entry_id, DonationNotFoundError)
    crm.get_contact(entry.donor_id)
    return entry


@dataclass(frozen=True)
class DonationRecord:
    """One Donation, refund, or chargeback as a Command returns it.

    `kind` is `donation`, `refund`, or `chargeback`. A refund or chargeback has a negative
    `amount` and names its original in `refund_of_id`. `void_reason` is empty unless the entry
    is voided. `entered_by` is the username of who entered it.
    """

    id: int
    kind: str
    refund_of_id: int | None
    donor_id: int
    date_accepted: date
    amount: Decimal
    payment_method: str
    check_number: str
    entered_by: str
    deposit_batch_id: int | None
    void_reason: str

    @classmethod
    def from_donation(cls, donation: Donation) -> DonationRecord:
        return cls(
            id=donation.id,
            kind=donation.kind,
            refund_of_id=donation.refund_of_id,
            donor_id=donation.donor_id,
            date_accepted=donation.date_accepted,
            amount=donation.amount,
            payment_method=donation.payment_method,
            check_number=donation.check_number,
            entered_by=donation.entered_by.username,
            deposit_batch_id=donation.deposit_batch_id,
            void_reason=donation.void_reason,
        )

    @property
    def voided(self) -> bool:
        return bool(self.void_reason)

    @property
    def is_refund(self) -> bool:
        """Whether the entry is a refund or chargeback, not a Donation."""
        return self.refund_of_id is not None

    @property
    def amount_shown(self) -> str:
        """The amount as people read it, such as "$250.00"."""
        return dollars(self.amount)

    @property
    def kind_label(self) -> str:
        """The kind as people read it: "Donation", "Refund", or "Chargeback"."""
        return Donation.Kind(self.kind).label

    @property
    def heading(self) -> str:
        """The entry's name, such as "Refund of $100.00"."""
        return f"{self.kind_label} of {dollars(abs(self.amount))}"

    @property
    def amount_and_method(self) -> str:
        """The amount and how it was paid, as people read them, such as "$250.00 by check"."""
        return f"{self.amount_shown} by {self.payment_method_label.lower()}"

    @property
    def payment_method_label(self) -> str:
        """The Payment method as people read it, such as "Check"."""
        return Donation.PaymentMethod(self.payment_method).label

    @property
    def payment_shown(self) -> str:
        """The Payment method with its check number, if any, such as "Check 1042"."""
        return f"{self.payment_method_label} {self.check_number}".strip()


@dataclass(frozen=True)
class RecordDonation(Command[DonationRecord]):
    """Record a hand-entered check or cash Donation, entered by the `Crm`'s actor.

    The Donor is any Contact the actor may read. An id absorbed in a merge gives the kept
    Contact.
    """

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    donor_id: int
    date_accepted: date
    amount: Decimal
    payment_method: str
    check_number: str = ""

    def validate(self, crm: Crm) -> None:
        self._donation(crm)

    def handle(self, crm: Crm) -> DonationRecord:
        donation = self._donation(crm)
        donation.save()
        return DonationRecord.from_donation(donation)

    def _donation(self, crm: Crm) -> Donation:
        return _checked_donation(
            crm,
            self.donor_id,
            self.date_accepted,
            self.amount,
            self.payment_method,
            self.check_number,
        )


@dataclass(frozen=True)
class RecordJointCheck(Command[list[DonationRecord]]):
    """Split a joint check, such as one from "Jane & Bob Smith", between two Donors.

    Each Donor gets a check Donation of their share, with the check's number and Date
    accepted. The shares must add up to the check. To record a joint check under one Donor,
    use `RecordDonation`.
    """

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    date_accepted: date
    check_number: str
    check_amount: Decimal
    first_donor_id: int
    first_amount: Decimal
    second_donor_id: int
    second_amount: Decimal

    def validate(self, crm: Crm) -> None:
        shares = self.first_amount + self.second_amount
        if shares != self.check_amount:
            raise ValidationError(
                f"The two amounts add up to {dollars(shares)}, but the check is for"
                f" {dollars(self.check_amount)}."
            )
        self._donations(crm)

    def handle(self, crm: Crm) -> list[DonationRecord]:
        donations = self._donations(crm)
        for donation in donations:
            donation.save()
        return [DonationRecord.from_donation(donation) for donation in donations]

    def _donations(self, crm: Crm) -> list[Donation]:
        """Return each Donor's Donation, checked and unsaved."""
        donations = [
            _checked_donation(
                crm,
                donor_id,
                self.date_accepted,
                amount,
                Donation.PaymentMethod.CHECK,
                self.check_number,
            )
            for donor_id, amount in (
                (self.first_donor_id, self.first_amount),
                (self.second_donor_id, self.second_amount),
            )
        ]
        # Compared after lookup, because an id absorbed in a merge gives the kept Contact.
        if donations[0].donor_id == donations[1].donor_id:
            raise ValidationError("Split a joint check between two different Donors.")
        return donations


@dataclass(frozen=True)
class ContactDonations(Command[list[DonationRecord]]):
    """List a Contact's Donations, newest Date accepted first."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    contact_id: int

    def handle(self, crm: Crm) -> list[DonationRecord]:
        contact = crm.get_contact(self.contact_id)
        donations = Donation.objects.filter(donor_id=contact.id).select_related("entered_by")
        return [
            DonationRecord.from_donation(donation)
            for donation in donations.order_by("-date_accepted", "-id")
        ]


@dataclass(frozen=True)
class MarkCorporateOrLaborDonor(Command[None]):
    """Mark the Contact as a Corporate or labor Donor, or with `marked=False`, unmark it."""

    permission: ClassVar[str] = DONATION_WRITE
    writes: ClassVar[bool] = True

    contact_id: int
    marked: bool

    def validate(self, crm: Crm) -> None:
        contact = crm.get_contact(self.contact_id)
        if self.marked and not may_be_marked(contact.fields):
            raise ValidationError("Only an organization can be a Corporate or labor Donor.")

    def handle(self, crm: Crm) -> None:
        contact = crm.get_contact(self.contact_id)
        set_corporate_or_labor_mark(contact.id, marked=self.marked)


@dataclass(frozen=True)
class IsCorporateOrLaborDonor(Command[bool]):
    """Say whether staff marked the Contact as a Corporate or labor Donor."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    contact_id: int

    def handle(self, crm: Crm) -> bool:
        contact = crm.get_contact(self.contact_id)
        return is_corporate_or_labor_donor(contact.id)


@dataclass(frozen=True)
class GetDonation(Command[DonationRecord]):
    """Return one Donation, refund, or chargeback."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    donation_id: int

    def handle(self, crm: Crm) -> DonationRecord:
        return DonationRecord.from_donation(find_entry(crm, self.donation_id, lock=False))


@dataclass(frozen=True)
class DonationRefunds(Command[list[DonationRecord]]):
    """List a Donation's refunds and chargebacks, voided ones included, newest first."""

    permission: ClassVar[str] = DONATION_READ
    writes: ClassVar[bool] = False

    donation_id: int

    def handle(self, crm: Crm) -> list[DonationRecord]:
        original = find_entry(crm, self.donation_id, lock=False)
        refunds = original.refunds.select_related("entered_by")
        return [
            DonationRecord.from_donation(refund)
            for refund in refunds.order_by("-date_accepted", "-id")
        ]


def _checked_donation(
    crm: Crm,
    donor_id: int,
    date_accepted: date,
    amount: Decimal,
    payment_method: str,
    check_number: str,
) -> Donation:
    """Return a Donation entered by the `Crm`'s actor, checked and unsaved.

    The Donor is any Contact the actor may read. An id absorbed in a merge gives the kept
    Contact.
    """
    donor = crm.get_contact(donor_id)
    donation = Donation(
        donor_id=donor.id,
        date_accepted=date_accepted,
        amount=amount,
        payment_method=payment_method,
        check_number=check_number.strip(),
        entered_by=crm.actor,
    )
    donation.full_clean()
    return donation
