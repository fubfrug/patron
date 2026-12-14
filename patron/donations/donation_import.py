"""The Donations import target: each CSV row is one Donation, with the details of its Donor.

A row finds or creates its Donor exactly as a Contacts import would, then records the Donation
through `RecordDonation`. A row whose amount or date can't be read fails, and the import goes
on with the next row.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils.formats import date_format

from patron.donations.commands import DONATION_WRITE, RecordDonation
from patron.plugin_contract import CONTACTS_TARGET, Crm, ImportedRecord, ImportTarget

DATE_ACCEPTED = "donations:date_accepted"
AMOUNT = "donations:amount"
PAYMENT_METHOD = "donations:payment_method"
CHECK_NUMBER = "donations:check_number"

# The colon keeps these names apart from every Contact field, since a custom field's name
# holds only lowercase letters, digits, and underscores.
DONATION_FIELDS = {
    DATE_ACCEPTED: "Date accepted",
    AMOUNT: "Amount",
    PAYMENT_METHOD: "Payment method",
    CHECK_NUMBER: "Check number",
}

# Whole dollars, with or without thousands commas, then any cents: "250", "$1,200.50".
DOLLARS = re.compile(r"\$?(?P<whole>\d+|\d{1,3}(?:,\d{3})+)(?P<cents>\.\d+)?")

# ISO dates, and the US month/day/year that Google Sheets exports, such as "1/15/2026".
DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y")


def _fields(crm: Crm) -> dict[str, str]:
    return {**CONTACTS_TARGET.fields(crm), **DONATION_FIELDS}


def _import_donation(crm: Crm, values: Mapping[str, str]) -> ImportedRecord:
    """Find or create the Donor, then record the row's Donation for them."""
    donation_values = {name: values.get(name, "") for name in DONATION_FIELDS}
    date_accepted = _date(donation_values[DATE_ACCEPTED])
    amount = _amount(donation_values[AMOUNT])
    contact_values = {name: value for name, value in values.items() if name not in DONATION_FIELDS}
    donor = CONTACTS_TARGET.import_row(crm, contact_values).match
    donation = crm.perform(
        RecordDonation(
            donor_id=donor.contact.id,
            date_accepted=date_accepted,
            amount=amount,
            payment_method=donation_values[PAYMENT_METHOD].strip().lower(),
            check_number=donation_values[CHECK_NUMBER],
        )
    )
    accepted = date_format(donation.date_accepted, "M j, Y")
    method = donation.payment_method_label.lower()
    return ImportedRecord(donor, f"{donation.amount_shown} by {method} on {accepted}")


def _amount(text: str) -> Decimal:
    """Read an amount of dollars, such as "250", "250.00", or "$1,200.50"."""
    found = DOLLARS.fullmatch(text.strip())
    if found is None:
        message = f"“{text}” is not an amount. Enter dollars, such as 250.00 or $1,200.50."
        raise ValidationError({"amount": message})
    return Decimal(found["whole"].replace(",", "") + (found["cents"] or ""))


def _date(text: str) -> date:
    for date_format_text in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), date_format_text).date()  # noqa: DTZ007
        except ValueError:
            continue
    message = f"“{text}” is not a date. Enter it as 2026-03-02 or 3/2/2026."
    raise ValidationError({"date_accepted": message})


DONATIONS_TARGET = ImportTarget(
    name="donations",
    label="Donations",
    permission=DONATION_WRITE,
    fields=_fields,
    required_fields=(*CONTACTS_TARGET.required_fields, DATE_ACCEPTED, AMOUNT, PAYMENT_METHOD),
    import_row=_import_donation,
)
