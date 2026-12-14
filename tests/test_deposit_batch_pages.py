"""Staff create Deposit batches, add Donations to them, and compare each total with the bank."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.donations.commands import RecordDonation
from patron.donations.deposit_batch_commands import (
    AddToDepositBatch,
    CreateDepositBatch,
    DepositBatchDonations,
    DepositBatches,
)
from patron.donations.refunds_and_voids import RecordRefund, VoidDonation

BATCHES_URL = "/donations/deposit-batches/"
DEPOSIT_DATE = date(2026, 3, 6)


@pytest.fixture
def clerk_client(client: Client, clerk_user: User) -> Client:
    client.force_login(clerk_user)
    return client


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def batch_id(clerk_crm: Crm) -> int:
    return clerk_crm.perform(CreateDepositBatch(DEPOSIT_DATE)).id


def _record(crm: Crm, donor_id: int, amount: str, accepted: date = date(2026, 3, 2)) -> int:
    return crm.perform(RecordDonation(donor_id, accepted, Decimal(amount), "cash")).id


def test_a_clerk_creates_a_batch_from_the_page_and_lands_on_it(
    clerk_client: Client, clerk_crm: Crm
) -> None:
    response = clerk_client.post(BATCHES_URL, {"deposit_date": "2026-03-06"})

    [batch] = clerk_crm.perform(DepositBatches())
    assert batch.deposit_date == DEPOSIT_DATE
    assert response.status_code == 302
    assert response.url == f"{BATCHES_URL}{batch.id}/"
    page = clerk_client.get(response.url).text
    assert "Deposit of Mar 6, 2026" in page
    assert "$0.00" in page


def test_the_batches_page_lists_each_batch_with_its_total(
    clerk_client: Client, clerk_crm: Crm, jane: int, batch_id: int
) -> None:
    donation = _record(clerk_crm, jane, "250.00")
    clerk_crm.perform(AddToDepositBatch(batch_id, (donation,)))

    page = clerk_client.get(BATCHES_URL).text

    assert f'href="{BATCHES_URL}{batch_id}/"' in page
    assert "Mar 6, 2026" in page
    assert "$250.00" in page


def test_a_clerk_adds_chosen_donations_and_the_batch_shows_its_total(
    clerk_client: Client, clerk_crm: Crm, jane: int, batch_id: int
) -> None:
    first = _record(clerk_crm, jane, "250.00")
    second = _record(clerk_crm, jane, "20.50")
    _record(clerk_crm, jane, "75.00")

    response = clerk_client.post(
        f"{BATCHES_URL}{batch_id}/add/", {"donations": [str(first), str(second)]}
    )

    assert response.status_code == 302
    assert response.url == f"{BATCHES_URL}{batch_id}/"
    batched = clerk_crm.perform(DepositBatchDonations(batch_id))
    assert {donation.id for donation in batched} == {first, second}
    page = clerk_client.get(response.url).text
    assert "$270.50" in page
    assert "2 Donations" in page
    assert "Jane Smith" in page


def test_the_batch_page_offers_only_unbatched_donations_accepted_by_the_deposit(
    clerk_client: Client, clerk_crm: Crm, jane: int, batch_id: int
) -> None:
    offered = _record(clerk_crm, jane, "11.00")
    too_late = _record(clerk_crm, jane, "12.00", accepted=date(2026, 3, 7))
    in_batch = _record(clerk_crm, jane, "13.00")
    clerk_crm.perform(AddToDepositBatch(batch_id, (in_batch,)))

    page = clerk_client.get(f"{BATCHES_URL}{batch_id}/").text

    assert f'name="donations" value="{offered}"' in page
    assert f'value="{too_late}"' not in page
    assert f'name="donations" value="{in_batch}"' not in page


def test_adding_nothing_shows_what_is_wrong(
    clerk_client: Client, clerk_crm: Crm, jane: int, batch_id: int
) -> None:
    _record(clerk_crm, jane, "11.00")

    response = clerk_client.post(f"{BATCHES_URL}{batch_id}/add/", {})

    assert response.status_code == 200
    assert "Choose at least one Donation" in response.text
    assert clerk_crm.perform(DepositBatchDonations(batch_id)) == []


def test_a_clerk_removes_a_donation_from_the_batch(
    clerk_client: Client, clerk_crm: Crm, jane: int, batch_id: int
) -> None:
    donation = _record(clerk_crm, jane, "250.00")
    clerk_crm.perform(AddToDepositBatch(batch_id, (donation,)))

    response = clerk_client.post(f"{BATCHES_URL}{batch_id}/remove/{donation}/")

    assert response.status_code == 302
    assert clerk_crm.perform(DepositBatchDonations(batch_id)) == []


def test_a_comptroller_sees_the_total_but_cannot_change_the_batch(
    client: Client, comptroller_user: User, clerk_crm: Crm, jane: int, batch_id: int
) -> None:
    donation = _record(clerk_crm, jane, "250.00")
    clerk_crm.perform(AddToDepositBatch(batch_id, (donation,)))
    client.force_login(comptroller_user)

    page = client.get(f"{BATCHES_URL}{batch_id}/").text

    assert "$250.00" in page
    assert "<form" not in page.split("<main", 1)[1]
    assert client.post(BATCHES_URL, {"deposit_date": "2026-03-09"}).status_code == 403
    assert client.post(f"{BATCHES_URL}{batch_id}/remove/{donation}/").status_code == 403
    assert len(clerk_crm.perform(DepositBatchDonations(batch_id))) == 1


def test_staff_without_the_donations_permissions_cannot_open_batches(
    staff_client: Client, donations_installed: None
) -> None:
    assert staff_client.get(BATCHES_URL).status_code == 403


def test_a_missing_batch_is_not_found(clerk_client: Client) -> None:
    assert clerk_client.get(f"{BATCHES_URL}999999/").status_code == 404


def test_the_main_menu_links_deposit_batches_for_donations_readers_only(
    client: Client, clerk_user: User, staff_user: User
) -> None:
    link = f'<a href="{BATCHES_URL}" aria-label="Deposit batches"'

    client.force_login(clerk_user)
    assert link in client.get("/contacts/").text
    assert '<p class="menu-group" id="menu-group-2">Donations</p>' in client.get("/contacts/").text

    client.force_login(staff_user)
    assert link not in client.get("/contacts/").text


def test_a_disabled_plugin_s_menu_link_leaves_the_menu(
    admin_crm: Crm, clerk_client: Client
) -> None:
    admin_crm.disable_plugin("donations")

    assert "Deposit batches" not in clerk_client.get("/contacts/").text


def test_a_voided_donation_shows_as_voided_and_leaves_the_total(
    clerk_client: Client, clerk_crm: Crm, comptroller_crm: Crm, jane: int, batch_id: int
) -> None:
    kept = _record(clerk_crm, jane, "250.00")
    voided = _record(clerk_crm, jane, "100.00")
    clerk_crm.perform(AddToDepositBatch(batch_id, (kept, voided)))
    comptroller_crm.perform(VoidDonation(voided, "Entered twice."))

    page = clerk_client.get(f"{BATCHES_URL}{batch_id}/").text

    assert "<strong>Voided</strong>" in page
    assert "$350.00" not in page
    assert '<dd class="figure-value">$250.00</dd>' in page


def test_the_batch_list_and_the_batch_page_show_the_same_total_and_count(
    clerk_client: Client, clerk_crm: Crm, comptroller_crm: Crm, jane: int, batch_id: int
) -> None:
    kept = _record(clerk_crm, jane, "250.00")
    voided = _record(clerk_crm, jane, "100.00")
    refunded = _record(clerk_crm, jane, "80.00")
    clerk_crm.perform(AddToDepositBatch(batch_id, (kept, voided, refunded)))
    comptroller_crm.perform(VoidDonation(voided, "Entered twice."))
    clerk_crm.perform(RecordRefund(refunded, date(2026, 3, 9), Decimal("30.00")))

    listed = clerk_client.get(BATCHES_URL).text
    page = clerk_client.get(f"{BATCHES_URL}{batch_id}/").text

    assert '<td class="number">2</td>' in listed
    assert '<td class="number">$330.00</td>' in listed
    assert '<dd class="figure-value">$330.00</dd>' in page
    assert "<dd>2 Donations</dd>" in page
