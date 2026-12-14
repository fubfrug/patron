"""Staff record a refund or chargeback, and a comptroller voids a Donation, from pages."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.donations.commands import ContactDonations, DonationRecord, RecordDonation

LAYOUT = [("Details", ("name",)), ("Giving", ("donations:donations",))]
INSPECTOR = re.compile(r'<aside class="inspector".*?</aside>', re.DOTALL)


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def check(clerk_crm: Crm, jane: int) -> DonationRecord:
    donation = RecordDonation(jane, date(2026, 3, 2), Decimal("250"), "check", "1042")
    return clerk_crm.perform(donation)


@pytest.fixture
def clerk_client(client: Client, clerk_user: User) -> Client:
    client.force_login(clerk_user)
    return client


@pytest.fixture
def comptroller_client(client: Client, comptroller_user: User) -> Client:
    client.force_login(comptroller_user)
    return client


@pytest.fixture
def panel_placed(admin_crm: Crm, donations_installed: None) -> None:
    admin_crm.set_contact_layout("person", LAYOUT)


def _refund(client: Client, donation_id: int, **overrides: str) -> object:
    form = {"kind": "refund", "refunded_on": "2026-04-01", "amount": "100", **overrides}
    return client.post(f"/donations/{donation_id}/refund/", form)


def _inspector(client: Client, contact_id: int) -> str:
    return INSPECTOR.search(client.get(f"/contacts/{contact_id}/").text).group(0)


def test_a_clerk_records_a_refund_from_a_page(
    clerk_client: Client, clerk_crm: Crm, jane: int, check: DonationRecord, panel_placed: None
) -> None:
    response = _refund(clerk_client, check.id)

    assert response.status_code == 302
    assert response.url == f"/donations/{check.id}/"
    refund, _ = clerk_crm.perform(ContactDonations(jane))
    assert refund.amount == Decimal("-100.00")
    page = clerk_client.get(response.url).text
    assert "Refunds" in page
    assert f'href="/donations/{refund.id}/"' in page
    inspector = _inspector(clerk_client, jane)
    assert "-$100.00 · Refund" in inspector
    assert f'href="/donations/{check.id}/"' in inspector


def test_a_clerk_records_a_chargeback_from_a_page(
    clerk_client: Client, clerk_crm: Crm, jane: int, check: DonationRecord
) -> None:
    _refund(clerk_client, check.id, kind="chargeback", amount="250")

    chargeback, _ = clerk_crm.perform(ContactDonations(jane))
    assert chargeback.kind == "chargeback"
    assert "Chargeback of $250.00" in clerk_client.get(f"/donations/{chargeback.id}/").text


def test_the_refund_form_refuses_more_than_the_original(
    clerk_client: Client, clerk_crm: Crm, jane: int, check: DonationRecord
) -> None:
    response = _refund(clerk_client, check.id, amount="300")

    assert response.status_code == 200
    assert "more than the $250.00 left to refund" in response.text
    assert clerk_crm.perform(ContactDonations(jane)) == [check]


def test_a_comptroller_voids_a_donation_from_a_page_and_it_shows_as_voided(
    comptroller_client: Client, jane: int, check: DonationRecord, panel_placed: None
) -> None:
    response = comptroller_client.post(f"/donations/{check.id}/void/", {"reason": "Bounced."})

    assert response.url == f"/donations/{check.id}/"
    page = comptroller_client.get(response.url).text
    assert "<strong>Voided:</strong> Bounced." in page
    assert "$250.00" in page
    assert "<strong>Voided</strong>" in _inspector(comptroller_client, jane)


def test_the_void_form_asks_for_a_reason(
    comptroller_client: Client, comptroller_crm: Crm, jane: int, check: DonationRecord
) -> None:
    response = comptroller_client.post(f"/donations/{check.id}/void/", {"reason": " "})

    assert response.status_code == 200
    assert "Enter the reason for the void." in response.text
    assert comptroller_crm.perform(ContactDonations(jane)) == [check]


def test_the_donation_page_offers_each_reader_only_their_actions(
    clerk_client: Client, comptroller_user: User, check: DonationRecord
) -> None:
    refund_link = f'href="/donations/{check.id}/refund/"'
    void_link = f'href="/donations/{check.id}/void/"'

    clerk_page = clerk_client.get(f"/donations/{check.id}/").text
    assert refund_link in clerk_page
    assert void_link not in clerk_page

    clerk_client.force_login(comptroller_user)
    comptroller_page = clerk_client.get(f"/donations/{check.id}/").text
    assert refund_link not in comptroller_page
    assert void_link in comptroller_page


def test_a_clerk_cannot_open_the_void_page(clerk_client: Client, check: DonationRecord) -> None:
    assert clerk_client.get(f"/donations/{check.id}/void/").status_code == 403
    assert clerk_client.post(f"/donations/{check.id}/void/", {"reason": "x"}).status_code == 403


def test_a_comptroller_cannot_open_the_refund_page(
    comptroller_client: Client, check: DonationRecord
) -> None:
    assert comptroller_client.get(f"/donations/{check.id}/refund/").status_code == 403
    assert _refund(comptroller_client, check.id).status_code == 403


def test_a_missing_donation_page_is_not_found(clerk_client: Client) -> None:
    assert clerk_client.get("/donations/999999/").status_code == 404
