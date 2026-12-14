"""The Donations plugin's own tables. A plugin may query its own tables directly."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class DepositBatch(models.Model):
    """A group of hand-entered Donations that went to the bank together."""

    # The day the batch went to the bank, to find it on the bank statement.
    deposit_date = models.DateField()

    class Meta:
        db_table = "donation_deposit_batches"

    def __str__(self) -> str:
        return f"Deposit of {self.deposit_date}"


class Donation(models.Model):
    """One gift of money from one Donor on one Date accepted, or a refund or chargeback of one.

    A refund or chargeback is a negative entry linked to its original Donation, so the original
    is never edited. A void marks a mistaken entry with its reason, and the entry stays. No path
    deletes a row: a trigger refuses it (migration 0003).

    `PROTECT` on the Donor makes a merge or erasure fail, instead of losing the Donation, when
    no handler moves or keeps it.
    """

    class Kind(models.TextChoices):
        DONATION = "donation", "Donation"
        REFUND = "refund", "Refund"
        CHARGEBACK = "chargeback", "Chargeback"

    class PaymentMethod(models.TextChoices):
        CHECK = "check", "Check"
        CASH = "cash", "Cash"

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.DONATION)
    # The Donation a refund or chargeback gives money back from. Empty for a Donation.
    refund_of = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="refunds"
    )
    donor = models.ForeignKey("core.Contact", on_delete=models.PROTECT, related_name="+")
    # For a refund or chargeback, the date the money went back.
    date_accepted = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        error_messages={"invalid_choice": "Choose a Payment method of check or cash."},
    )
    check_number = models.CharField(max_length=30, blank=True)
    deposit_batch = models.ForeignKey(
        DepositBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="donations"
    )
    # The person who entered the Donation, so questions go to them.
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    # Why a comptroller voided the entry. Empty means the entry is not voided.
    void_reason = models.TextField(blank=True)

    class Meta:
        db_table = "donations"
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(kind="donation") | models.Q(amount__gt=0),
                name="donation_amount_more_than_zero",
                violation_error_message="Enter an amount more than zero.",
            ),
            models.CheckConstraint(
                condition=models.Q(kind="donation") | models.Q(amount__lt=0),
                name="refund_amount_less_than_zero",
                violation_error_message="Enter a refund amount more than zero.",
            ),
            models.CheckConstraint(
                condition=models.Q(kind="donation", refund_of__isnull=True)
                | (~models.Q(kind="donation") & models.Q(refund_of__isnull=False)),
                name="refund_links_its_original",
                violation_error_message="A refund or chargeback needs its original Donation.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount} on {self.date_accepted}"

    @property
    def voided(self) -> bool:
        return bool(self.void_reason)

    def live_refunds(self) -> models.QuerySet[Donation]:
        """Return this Donation's refunds and chargebacks that are not voided."""
        return self.refunds.filter(void_reason="")

    def clean(self) -> None:
        """A check Donation carries its check number. No other entry has one."""
        is_check = (
            self.kind == self.Kind.DONATION and self.payment_method == self.PaymentMethod.CHECK
        )
        if is_check and not self.check_number:
            raise ValidationError({"check_number": "Enter the check number."})
        if not is_check and self.check_number:
            raise ValidationError({"check_number": "Only a check has a check number."})


class CorporateOrLaborDonor(models.Model):
    """The mark that says a Donor is a Corporate or labor Donor. Unmarking deletes the row.

    Read the mark only through `corporate_or_labor_donors`. `PROTECT` on the Donor makes a
    merge fail, instead of losing the mark, when no handler moves it.
    """

    donor = models.OneToOneField("core.Contact", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "donations_corporate_or_labor_donors"

    def __str__(self) -> str:
        return f"Corporate or labor Donor {self.donor_id}"
