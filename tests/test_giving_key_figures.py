"""Donations offers Key figures: Lifetime giving, Given this year, and Last Donation."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from patron.core.crm import Crm
from patron.donations.commands import RecordDonation
from patron.donations.refunds_and_voids import RecordRefund, VoidDonation

FIGURES = ("donations:lifetime_giving", "donations:given_this_year", "donations:last_donation")
ROW = re.compile(r'<section class="key-figures".*?</section>', re.DOTALL)


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def figures_placed(admin_crm: Crm, donations_installed: None) -> None:
    admin_crm.set_contact_layout("person", [], key_figures=list(FIGURES))


def _row(client: Client, contact_id: int) -> list[tuple[str, str, str]]:
    """Return each shown Key figure as (label, value, note)."""
    page = client.get(f"/contacts/{contact_id}/").text
    found = ROW.search(page)
    if not found:
        return []
    figures = re.findall(
        r"<dt>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>\s*(?:<dd class=\"figure-note\">(.*?)</dd>)?",
        found.group(0),
    )
    return [(label, value, note) for label, value, note in figures]


def test_the_figures_sum_and_show_the_newest_donation(
    client: Client, clerk_user: User, clerk_crm: Crm, jane: int, figures_placed: None
) -> None:
    today = timezone.localdate()
    last_year = date(today.year - 1, 6, 1)
    clerk_crm.perform(RecordDonation(jane, last_year, Decimal("1000"), "check", "77"))
    clerk_crm.perform(RecordDonation(jane, date(today.year, 1, 1), Decimal("20.50"), "cash"))
    clerk_crm.perform(RecordDonation(jane, today, Decimal("250"), "check", "1042"))
    client.force_login(clerk_user)

    assert _row(client, jane) == [
        ("Lifetime giving", "$1,270.50", ""),
        ("Given this year", "$270.50", ""),
        ("Last Donation", today.strftime("%b %-d, %Y"), "$250.00 by check"),
    ]


def test_a_donor_with_no_gift_this_year_shows_only_lifetime_and_last(
    client: Client, clerk_user: User, clerk_crm: Crm, jane: int, figures_placed: None
) -> None:
    long_ago = timezone.localdate() - timedelta(days=800)
    clerk_crm.perform(RecordDonation(jane, long_ago, Decimal("40"), "cash"))
    client.force_login(clerk_user)

    labels = [label for label, _, _ in _row(client, jane)]

    assert labels == ["Lifetime giving", "Last Donation"]


def test_a_contact_with_no_donations_shows_no_giving_figures(
    client: Client, clerk_user: User, jane: int, figures_placed: None
) -> None:
    client.force_login(clerk_user)

    assert _row(client, jane) == []


def test_a_reader_who_may_not_read_donations_sees_no_giving_figures(
    staff_client: Client, clerk_crm: Crm, jane: int, figures_placed: None
) -> None:
    clerk_crm.perform(RecordDonation(jane, timezone.localdate(), Decimal("40"), "cash"))

    assert _row(staff_client, jane) == []


def test_the_figures_take_out_refunds_and_skip_voided_entries(
    client: Client,
    clerk_user: User,
    clerk_crm: Crm,
    comptroller_crm: Crm,
    jane: int,
    figures_placed: None,
) -> None:
    today = timezone.localdate()
    last_year = clerk_crm.perform(
        RecordDonation(jane, date(today.year - 1, 6, 1), Decimal("1000"), "check", "77")
    )
    cash = clerk_crm.perform(RecordDonation(jane, date(today.year, 1, 1), Decimal("20"), "cash"))
    mistake = clerk_crm.perform(RecordDonation(jane, today, Decimal("250"), "check", "1042"))
    # A refund counts against the year of the Donation it gives money back from.
    clerk_crm.perform(RecordRefund(last_year.id, today, Decimal("400")))
    clerk_crm.perform(RecordRefund(cash.id, today, Decimal("5"), kind="chargeback"))
    wrong_refund = clerk_crm.perform(RecordRefund(cash.id, today, Decimal("15")))
    comptroller_crm.perform(VoidDonation(wrong_refund.id, "Refunded the wrong Donation."))
    comptroller_crm.perform(VoidDonation(mistake.id, "Entered twice."))
    client.force_login(clerk_user)

    assert _row(client, jane) == [
        ("Lifetime giving", "$615.00", ""),
        ("Given this year", "$15.00", ""),
        ("Last Donation", date(today.year, 1, 1).strftime("%b %-d, %Y"), "$20.00 by cash"),
    ]
