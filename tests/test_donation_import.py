"""Importing Donations from a CSV file, such as the Google Sheet's giving history.

These tests check results only through `Crm` and Donations Commands, never by querying the
Donations tables, so they can rerun over HTTP in phase 4.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.donations.commands import ContactDonations

SHEET = (
    "Name,Email,Date,Amount,Method,Check #\n"
    "Maria Ortega,maria@example.org,2026-03-02,250.00,Check,1042\n"
    'James Lee,,1/15/2026,"$1,200.50",cash,\n'
)
MAPPING = [
    "name",
    "email",
    "donations:date_accepted",
    "donations:amount",
    "donations:payment_method",
    "donations:check_number",
]


@pytest.fixture
def importer(admin_crm: Crm, admin_user: User, donations_installed: None) -> Crm:
    """The Admin, who may import, and who also records Donations as a Donations clerk."""
    [clerk] = [role for role in admin_crm.list_roles() if role.name == "Donations clerk"]
    admin_crm.create_group("Donations clerks", role_ids=[clerk.id], member_ids=[admin_user.id])
    return admin_crm


def donations_of(crm: Crm, name: str) -> list[tuple[date, Decimal, str, str]]:
    """Return each Donation of the one Contact with this name, read through Commands."""
    [contact] = crm.search_contacts(name)
    return [
        (donation.date_accepted, donation.amount, donation.payment_method, donation.check_number)
        for donation in crm.perform(ContactDonations(contact.id))
    ]


def test_the_dry_run_lists_the_donations_it_would_create_and_writes_nothing(
    importer: Crm,
) -> None:
    report = importer.dry_run_import("donations", SHEET, MAPPING)

    assert [(row.line, row.contact.heading, row.summary) for row in report.new_records] == [
        (2, "Maria Ortega", "$250.00 by check on Mar 2, 2026"),
        (3, "James Lee", "$1,200.50 by cash on Jan 15, 2026"),
    ]
    assert report.records_label == "Donations"
    assert [row.contact.heading for row in report.new_contacts] == ["Maria Ortega", "James Lee"]
    assert importer.search_contacts("Maria Ortega") == []


def test_confirming_records_each_donation_through_commands(importer: Crm) -> None:
    report = importer.confirm_import("donations", SHEET, MAPPING, dry_run_token="first")

    assert len(report.new_records) == 2
    assert donations_of(importer, "Maria Ortega") == [
        (date(2026, 3, 2), Decimal("250.00"), "check", "1042")
    ]
    assert donations_of(importer, "James Lee") == [
        (date(2026, 1, 15), Decimal("1200.50"), "cash", "")
    ]


@pytest.mark.parametrize(
    ("date_text", "amount", "reason"),
    [
        ("2026-03-02", "lots", "amount: “lots” is not an amount."),
        ("2026-03-02", "-50", "amount: “-50” is not an amount."),
        ("2026-03-02", "1,25", "amount: “1,25” is not an amount."),
        ("2026-03-02", "0", "Enter an amount more than zero."),
        ("2026-03-02", "12.345", "amount: Ensure that there are no more than 2 decimal places."),
        ("2026-03-02", "", "amount: “” is not an amount."),
        ("March 2nd", "250", "date_accepted: “March 2nd” is not a date."),
        ("2026-02-30", "250", "date_accepted: “2026-02-30” is not a date."),
        ("13/2/2026", "250", "date_accepted: “13/2/2026” is not a date."),
    ],
)
def test_a_row_with_a_bad_amount_or_date_is_reported_and_skipped(
    importer: Crm, date_text: str, amount: str, reason: str
) -> None:
    sheet = (
        "Name,Email,Date,Amount,Method,Check #\n"
        f'Bad Row,bad@example.org,{date_text},"{amount}",cash,\n'
        "Maria Ortega,maria@example.org,2026-03-02,250.00,check,1042\n"
    )

    report = importer.confirm_import("donations", sheet, MAPPING, dry_run_token="first")

    [failed] = report.failed_rows
    assert failed.line == 2
    assert failed.reason.startswith(reason)
    assert [row.line for row in report.new_records] == [3]
    assert importer.search_contacts("Bad Row") == []
    assert len(donations_of(importer, "Maria Ortega")) == 1


def test_a_row_the_donation_refuses_creates_no_donor(importer: Crm) -> None:
    sheet = (
        "Name,Email,Date,Amount,Method,Check #\n"
        "Bad Row,bad@example.org,2026-03-02,250,check,\n"
        "Other Row,other@example.org,2026-03-02,250,wire,\n"
    )

    report = importer.confirm_import("donations", sheet, MAPPING, dry_run_token="first")

    assert [(row.line, row.reason) for row in report.failed_rows] == [
        (2, "check_number: Enter the check number."),
        (3, "payment_method: Choose a Payment method of check or cash."),
    ]
    assert report.new_records == []
    assert importer.search_contacts("Bad Row") == []


def test_an_admin_maps_columns_to_contact_and_donation_fields(importer: Crm) -> None:
    fields = importer.import_fields("donations")

    assert fields["name"] == "Name"
    assert fields["email"] == "Email"
    assert list(fields)[-4:] == [
        "donations:date_accepted",
        "donations:amount",
        "donations:payment_method",
        "donations:check_number",
    ]
    assert fields["donations:payment_method"] == "Payment method"


def test_the_import_needs_a_column_for_each_donation_detail(importer: Crm) -> None:
    mapping = [*MAPPING[:4], "", "donations:check_number"]

    with pytest.raises(ValidationError, match="Map a column to Payment method"):
        importer.dry_run_import("donations", SHEET, mapping)


def test_a_row_whose_email_matches_a_contact_gives_that_contact_the_donation(
    importer: Crm,
) -> None:
    maria = importer.create_contact({"kind": "person", "name": "Maria Ortega-Diaz"})
    importer.update_contact(maria.id, {"email": "maria@example.org"})

    report = importer.confirm_import("donations", SHEET, MAPPING, dry_run_token="first")

    assert [row.contact.id for row in report.matched_contacts] == [maria.id]
    assert [row.contact.id for row in report.new_records][0] == maria.id
    assert donations_of(importer, "Maria Ortega-Diaz") == [
        (date(2026, 3, 2), Decimal("250.00"), "check", "1042")
    ]


def test_a_donations_clerk_may_not_import(clerk_crm: Crm) -> None:
    assert clerk_crm.import_targets() == []
    with pytest.raises(PermissionDeniedError, match="core:contact.import"):
        clerk_crm.dry_run_import("donations", SHEET, MAPPING)


def test_an_admin_who_does_not_record_donations_is_not_offered_them(
    admin_crm: Crm, donations_installed: None
) -> None:
    assert [target.name for target in admin_crm.import_targets()] == ["contacts"]
    with pytest.raises(PermissionDeniedError, match="donations:donation.write"):
        admin_crm.dry_run_import("donations", SHEET, MAPPING)


def test_donations_are_not_offered_until_the_plugin_is_installed(admin_crm: Crm) -> None:
    assert [target.name for target in admin_crm.import_targets()] == ["contacts"]


def test_the_dry_run_page_shows_the_donations_it_would_create(
    client: Client, importer: Crm, admin_user: User
) -> None:
    client.force_login(admin_user)
    sheet = SimpleUploadedFile("giving.csv", SHEET.encode(), content_type="text/csv")
    mapping_page = client.post("/contacts/import/", {"target": "donations", "file": sheet}).text
    columns = {f"column_{index}": name for index, name in enumerate(MAPPING)}

    page = client.post("/contacts/import/dry-run/", columns).text

    assert '<option value="donations:amount" selected>Amount</option>' in mapping_page
    assert "New Donations (2)" in page
    assert "Line 3: $1,200.50 by cash on Jan 15, 2026</span> <span>James Lee</span>" in page
    assert importer.search_contacts("James Lee") == []
