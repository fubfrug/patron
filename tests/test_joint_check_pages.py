"""Staff choose whether to split a joint check between two Donors or record it under one."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.donations.commands import ContactDonations


@pytest.fixture
def clerk_client(client: Client, clerk_user: User) -> Client:
    client.force_login(clerk_user)
    return client


@pytest.fixture
def jane(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id


@pytest.fixture
def bob(clerk_crm: Crm, jane: int) -> int:
    bob_id = clerk_crm.create_contact({"kind": "person", "name": "Bob Smith"}).id
    clerk_crm.add_relationship(jane, "spouse", bob_id)
    return bob_id


def _joint_check(client: Client, contact_id: int, **overrides: str) -> object:
    form = {
        "date_accepted": "2026-03-02",
        "check_number": "2210",
        "amount": "500.00",
        "handling": "split",
        "first_amount": "300.00",
        "second_amount": "200.00",
        **overrides,
    }
    return client.post(f"/donations/contacts/{contact_id}/joint-check/", form)


def test_a_clerk_splits_a_joint_check_between_two_donors(
    clerk_client: Client, clerk_crm: Crm, jane: int, bob: int
) -> None:
    response = _joint_check(clerk_client, jane, second_donor=str(bob))

    assert response.status_code == 302
    assert response.url == f"/contacts/{jane}/"
    [jane_donation] = clerk_crm.perform(ContactDonations(jane))
    [bob_donation] = clerk_crm.perform(ContactDonations(bob))
    assert jane_donation.amount == Decimal("300.00")
    assert bob_donation.amount == Decimal("200.00")
    assert jane_donation.check_number == bob_donation.check_number == "2210"


def test_a_clerk_records_a_joint_check_under_one_donor(
    clerk_client: Client, clerk_crm: Crm, jane: int, bob: int
) -> None:
    _joint_check(clerk_client, jane, handling="one", first_amount="", second_amount="")

    [jane_donation] = clerk_crm.perform(ContactDonations(jane))
    assert jane_donation.amount == Decimal("500.00")
    assert jane_donation.check_number == "2210"
    assert clerk_crm.perform(ContactDonations(bob)) == []


def test_a_split_that_does_not_add_up_shows_what_is_wrong(
    clerk_client: Client, clerk_crm: Crm, jane: int, bob: int
) -> None:
    response = _joint_check(clerk_client, jane, second_donor=str(bob), second_amount="100.00")

    assert response.status_code == 200
    assert "add up to $400.00, but the check is for $500.00" in response.text
    assert clerk_crm.perform(ContactDonations(jane)) == []
    assert clerk_crm.perform(ContactDonations(bob)) == []


def test_a_split_asks_for_the_other_donor_and_both_amounts(
    clerk_client: Client, clerk_crm: Crm, jane: int, bob: int
) -> None:
    response = _joint_check(clerk_client, jane, first_amount="", second_amount="")

    assert "Choose the other Donor." in response.text
    assert "Enter each Donor&#x27;s amount." in response.text
    assert clerk_crm.perform(ContactDonations(jane)) == []


def test_the_other_donor_is_chosen_from_the_contact_s_relationships(
    clerk_client: Client, clerk_crm: Crm, jane: int, bob: int
) -> None:
    stranger = clerk_crm.create_contact({"kind": "person", "name": "Sam Stranger"}).id

    page = clerk_client.get(f"/donations/contacts/{jane}/joint-check/").text
    refused = _joint_check(clerk_client, jane, second_donor=str(stranger))

    assert "Bob Smith" in page
    assert "Sam Stranger" not in page
    assert refused.status_code == 200
    assert clerk_crm.perform(ContactDonations(stranger)) == []


def test_a_contact_with_no_relationships_is_told_how_to_split(
    clerk_client: Client, jane: int
) -> None:
    page = clerk_client.get(f"/donations/contacts/{jane}/joint-check/").text

    assert "add a Relationship" in page


def test_the_record_page_links_to_the_joint_check_page(clerk_client: Client, jane: int) -> None:
    page = clerk_client.get(f"/donations/contacts/{jane}/new/").text

    assert f'href="/donations/contacts/{jane}/joint-check/"' in page


def test_staff_without_the_permission_cannot_record_a_joint_check(
    staff_client: Client, clerk_crm: Crm, jane: int, bob: int
) -> None:
    assert staff_client.get(f"/donations/contacts/{jane}/joint-check/").status_code == 403
    assert _joint_check(staff_client, jane, second_donor=str(bob)).status_code == 403
    assert clerk_crm.perform(ContactDonations(jane)) == []
