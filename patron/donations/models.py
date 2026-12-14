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
    """One gift of money from one Donor on one Date accepted.

    `PROTECT` on the Donor makes a merge or erasure fail, instead of losing the Donation, when
    no handler moves or keeps it.
    """

    class PaymentMethod(models.TextChoices):
        CHECK = "check", "Check"
        CASH = "cash", "Cash"

    donor = models.ForeignKey("core.Contact", on_delete=models.PROTECT, related_name="+")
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

    class Meta:
        db_table = "donations"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="donation_amount_more_than_zero",
                violation_error_message="Enter an amount more than zero.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount} on {self.date_accepted}"

    def clean(self) -> None:
        """A check carries its check number. No other Payment method has one."""
        is_check = self.payment_method == self.PaymentMethod.CHECK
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
