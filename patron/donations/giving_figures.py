"""The Key figures Donations offers: Lifetime giving, Given this year, and Last Donation.

Each one reads the Contact's Donations through the `ContactDonations` Command, so a reader
without `donations:donation.read` never sees it.
"""

from __future__ import annotations

from django.utils import timezone
from django.utils.formats import date_format

from patron.donations.commands import DONATION_READ, ContactDonations, DonationRecord
from patron.donations.money import dollars
from patron.plugin_contract import ContactRecord, Crm, Figure, KeyFigure


def _donations(crm: Crm, record: ContactRecord) -> list[DonationRecord]:
    return crm.perform(ContactDonations(record.id))


def _total(donations: list[DonationRecord]) -> Figure | None:
    """Show the sum of the Donations, or nothing when there are none."""
    if not donations:
        return None
    return Figure(dollars(sum(donation.amount for donation in donations)))


def _lifetime_giving(crm: Crm, record: ContactRecord) -> Figure | None:
    return _total(_donations(crm, record))


def _given_this_year(crm: Crm, record: ContactRecord) -> Figure | None:
    """Total the Donations whose Date accepted falls in the current calendar year."""
    year = timezone.localdate().year
    donations = _donations(crm, record)
    return _total([donation for donation in donations if donation.date_accepted.year == year])


def _last_donation(crm: Crm, record: ContactRecord) -> Figure | None:
    """Show the newest Donation's Date accepted, with its amount and Payment method."""
    donations = _donations(crm, record)
    if not donations:
        return None
    newest = donations[0]
    method = newest.payment_method_label.lower()
    return Figure(
        date_format(newest.date_accepted, "M j, Y"), note=f"{newest.amount_shown} by {method}"
    )


GIVING_FIGURES = (
    KeyFigure("donations:lifetime_giving", "Lifetime giving", DONATION_READ, _lifetime_giving),
    KeyFigure("donations:given_this_year", "Given this year", DONATION_READ, _given_this_year),
    KeyFigure("donations:last_donation", "Last Donation", DONATION_READ, _last_donation),
)
