"""Staff record a check or cash Donation from a page, and see it in the Donations panel."""

from __future__ import annotations

import re

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.donations.commands import ContactDonations

DONATIONS_PANEL = "donations:donations"
LAYOUT = [("Details", ("name",)), ("Giving", (DONATIONS_PANEL,))]
DONATION_LINK = re.compile(r'href="/donations/\d+/"')
INSPECTOR = re.compile(r'<aside class="inspector".*?</aside>', re.DOTALL)


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def panel_placed(admin_crm: Crm, donations_installed: None) -> None:
    admin_crm.set_contact_layout("person", LAYOUT)


@pytest.fixture
def clerk_client(client: Client, clerk_user: User) -> Client:
    client.force_login(clerk_user)
    return client


def _inspector(client: Client, contact_id: int) -> str:
    page = client.get(f"/contacts/{contact_id}/")
    assert page.status_code == 200
    return INSPECTOR.search(page.text).group(0)


def _record(client: Client, contact_id: int, **overrides: str) -> object:
    form = {
        "date_accepted": "2026-03-02",
        "amount": "250.00",
        "payment_method": "check",
        "check_number": "1042",
        **overrides,
    }
    return client.post(f"/donations/contacts/{contact_id}/new/", form)


def test_a_clerk_records_a_check_from_a_page_and_it_shows_in_the_panel(
    clerk_client: Client, clerk_crm: Crm, jane: int, panel_placed: None
) -> None:
    response = _record(clerk_client, jane)

    assert response.status_code == 302
    assert response.url == f"/contacts/{jane}/"
    [donation] = clerk_crm.perform(ContactDonations(jane))
    assert donation.check_number == "1042"
    inspector = _inspector(clerk_client, jane)
    assert "<h2>Giving</h2>" in inspector
    assert "$250.00" in inspector
    assert "Check 1042" in inspector
    assert "Mar 2, 2026" in inspector


def test_a_clerk_records_cash_from_a_page(
    clerk_client: Client, clerk_crm: Crm, jane: int, panel_placed: None
) -> None:
    _record(clerk_client, jane, amount="20", payment_method="cash", check_number="")

    [donation] = clerk_crm.perform(ContactDonations(jane))
    assert donation.payment_method == "cash"
    assert "Cash" in _inspector(clerk_client, jane)


def test_the_record_form_shows_what_is_wrong_and_records_nothing(
    clerk_client: Client, clerk_crm: Crm, jane: int
) -> None:
    response = _record(clerk_client, jane, amount="0")

    assert response.status_code == 200
    assert "Enter an amount more than zero." in response.text
    assert clerk_crm.perform(ContactDonations(jane)) == []


def test_the_record_form_asks_for_the_check_number(
    clerk_client: Client, clerk_crm: Crm, jane: int
) -> None:
    response = _record(clerk_client, jane, check_number="")

    assert "Enter the check number." in response.text
    assert clerk_crm.perform(ContactDonations(jane)) == []


def test_the_panel_links_to_the_record_form_for_a_clerk(
    clerk_client: Client, jane: int, panel_placed: None
) -> None:
    inspector = _inspector(clerk_client, jane)

    assert "No Donations" in inspector
    assert f'href="/donations/contacts/{jane}/new/"' in inspector


def test_staff_without_the_permission_cannot_record_or_see_the_panel(
    staff_client: Client, clerk_crm: Crm, jane: int, panel_placed: None
) -> None:
    assert staff_client.get(f"/donations/contacts/{jane}/new/").status_code == 403
    assert _record(staff_client, jane).status_code == 403
    assert clerk_crm.perform(ContactDonations(jane)) == []

    assert "Giving" not in _inspector(staff_client, jane)


def test_a_comptroller_sees_the_panel_but_no_record_link(
    client: Client, comptroller_user: User, clerk_client: Client, jane: int, panel_placed: None
) -> None:
    _record(clerk_client, jane)
    client.force_login(comptroller_user)

    inspector = _inspector(client, jane)

    assert "$250.00" in inspector
    assert "/new/" not in inspector


def test_a_disabled_plugin_s_panel_leaves_the_page_and_keeps_its_place(
    admin_crm: Crm, clerk_client: Client, jane: int, panel_placed: None
) -> None:
    admin_crm.disable_plugin("donations")

    assert "Giving" not in _inspector(clerk_client, jane)
    admin_crm.set_contact_layout("person", LAYOUT)

    admin_crm.enable_plugin("donations")
    assert "No Donations" in _inspector(clerk_client, jane)


def test_the_panel_links_every_donation_so_an_older_one_can_be_refunded(
    clerk_client: Client, clerk_crm: Crm, jane: int, panel_placed: None
) -> None:
    for day in ("01", "02", "03", "04"):
        _record(clerk_client, jane, date_accepted=f"2026-03-{day}")
    # Newest first, so the oldest Donation is last.
    oldest = clerk_crm.perform(ContactDonations(jane))[-1]
    all_url = f"/donations/contacts/{jane}/"

    inspector = _inspector(clerk_client, jane)
    assert f'<a href="{all_url}">All 4 Donations</a>' in inspector
    assert f'href="/donations/{oldest.id}/"' not in inspector

    listed = clerk_client.get(all_url).text
    assert len(DONATION_LINK.findall(listed)) == 4
    assert f'<a href="/donations/{oldest.id}/">Mar 1, 2026</a>' in listed
    donation_page = clerk_client.get(f"/donations/{oldest.id}/").text
    assert f'href="/donations/{oldest.id}/refund/"' in donation_page


def test_the_panel_has_no_list_link_when_it_shows_every_donation(
    clerk_client: Client, jane: int, panel_placed: None
) -> None:
    _record(clerk_client, jane)

    assert "All 1 Donations" not in _inspector(clerk_client, jane)


def test_staff_without_the_permission_cannot_list_a_contact_s_donations(
    staff_client: Client, donations_installed: None, crm: Crm
) -> None:
    jane = crm.create_contact({"kind": "person", "name": "Jane Smith"}).id

    assert staff_client.get(f"/donations/contacts/{jane}/").status_code == 403
