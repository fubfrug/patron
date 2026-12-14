"""The Key figures Donations offers: Lifetime giving, Given this year, and Last Donation.

Each one reads the Contact's Donations through the `ContactDonations` Command, so a reader
without `donations:donation.read` never sees it. Each one leaves out voided entries, and counts
a Donation at what the organization kept after its refunds and chargebacks.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.utils import timezone
from django.utils.formats import date_format

from patron.donations.commands import DONATION_READ, ContactDonations, DonationRecord
from patron.donations.money import dollars
from patron.plugin_contract import ContactRecord, Crm, Figure, KeyFigure


@dataclass(frozen=True)
class _KeptDonation:
    """A Donation that is not voided, with the amount kept after its refunds."""

    donation: DonationRecord
    kept: Decimal


def _kept_donations(crm: Crm, record: ContactRecord) -> list[_KeptDonation]:
    """Return the Contact's Donations that are not voided, newest Date accepted first."""
    entries = [entry for entry in crm.perform(ContactDonations(record.id)) if not entry.voided]
    refunded: defaultdict[int, Decimal] = defaultdict(Decimal)
    for entry in entries:
        if entry.refund_of_id is not None:
            refunded[entry.refund_of_id] += entry.amount
    return [
        _KeptDonation(entry, entry.amount + refunded[entry.id])
        for entry in entries
        if entry.refund_of_id is None
    ]


def _total(donations: list[_KeptDonation]) -> Figure | None:
    """Show the sum kept from the Donations, or nothing when there are none."""
    if not donations:
        return None
    return Figure(dollars(sum(donation.kept for donation in donations)))


def _lifetime_giving(crm: Crm, record: ContactRecord) -> Figure | None:
    return _total(_kept_donations(crm, record))


def _given_this_year(crm: Crm, record: ContactRecord) -> Figure | None:
    """Total the Donations whose Date accepted falls in the current calendar year.

    A refund counts against the year of the Donation it gives money back from.
    """
    year = timezone.localdate().year
    donations = _kept_donations(crm, record)
    return _total([kept for kept in donations if kept.donation.date_accepted.year == year])


def _last_donation(crm: Crm, record: ContactRecord) -> Figure | None:
    """Show the newest Donation's Date accepted, with its amount and Payment method."""
    donations = _kept_donations(crm, record)
    if not donations:
        return None
    newest = donations[0].donation
    method = newest.payment_method_label.lower()
    return Figure(
        date_format(newest.date_accepted, "M j, Y"), note=f"{newest.amount_shown} by {method}"
    )


GIVING_FIGURES = (
    KeyFigure("donations:lifetime_giving", "Lifetime giving", DONATION_READ, _lifetime_giving),
    KeyFigure("donations:given_this_year", "Given this year", DONATION_READ, _given_this_year),
    KeyFigure("donations:last_donation", "Last Donation", DONATION_READ, _last_donation),
)
