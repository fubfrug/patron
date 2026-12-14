"""Staff mark and unmark a Corporate or labor Donor from the Contact page, and see the mark."""

from __future__ import annotations

import re

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm
from patron.donations.commands import IsCorporateOrLaborDonor, MarkCorporateOrLaborDonor

LAYOUT = [("Details", ("name",)), ("Giving", ("donations:donations",))]
INSPECTOR = re.compile(r'<aside class="inspector".*?</aside>', re.DOTALL)
MARK = "Corporate or labor Donor"


@pytest.fixture
def acme(clerk_crm: Crm) -> int:
    return clerk_crm.create_contact({"kind": "organization", "name": "Acme Corp"}).id


@pytest.fixture(autouse=True)
def panel_placed(admin_crm: Crm, donations_installed: None) -> None:
    admin_crm.set_contact_layout("organization", LAYOUT)
    admin_crm.set_contact_layout("person", LAYOUT)


@pytest.fixture
def clerk_client(client: Client, clerk_user: User) -> Client:
    client.force_login(clerk_user)
    return client


@pytest.fixture
def comptroller_client(client: Client, comptroller_user: User) -> Client:
    client.force_login(comptroller_user)
    return client


def _inspector(client: Client, contact_id: int) -> str:
    page = client.get(f"/contacts/{contact_id}/")
    assert page.status_code == 200
    return INSPECTOR.search(page.text).group(0)


def _mark_url(contact_id: int) -> str:
    return f"/donations/contacts/{contact_id}/corporate-or-labor/"


def test_a_clerk_marks_a_donor_from_the_contact_page_and_the_mark_shows(
    clerk_client: Client, clerk_crm: Crm, acme: int
) -> None:
    assert f"<strong>{MARK}</strong>" not in _inspector(clerk_client, acme)

    response = clerk_client.post(_mark_url(acme), {"marked": "true"})

    assert response.status_code == 302
    assert response.url == f"/contacts/{acme}/"
    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True
    inspector = _inspector(clerk_client, acme)
    assert f"<strong>{MARK}</strong>" in inspector
    assert "Unmark" in inspector


def test_a_clerk_unmarks_a_donor_from_the_contact_page(
    clerk_client: Client, clerk_crm: Crm, acme: int
) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    clerk_client.post(_mark_url(acme), {"marked": "false"})

    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is False
    assert f"<strong>{MARK}</strong>" not in _inspector(clerk_client, acme)


def test_a_comptroller_sees_the_mark_but_no_button_and_cannot_post(
    comptroller_client: Client, clerk_crm: Crm, acme: int
) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))

    inspector = _inspector(comptroller_client, acme)
    response = comptroller_client.post(_mark_url(acme), {"marked": "false"})

    assert f"<strong>{MARK}</strong>" in inspector
    assert _mark_url(acme) not in inspector
    assert response.status_code == 403
    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is True


def test_a_person_has_no_mark_button(clerk_client: Client, clerk_crm: Crm) -> None:
    jane = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"}).id

    assert _mark_url(jane) not in _inspector(clerk_client, jane)


def test_marking_takes_a_post_only(clerk_client: Client, clerk_crm: Crm, acme: int) -> None:
    response = clerk_client.get(_mark_url(acme))

    assert response.status_code == 405
    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is False


def test_a_marked_contact_whose_kind_changed_to_person_can_still_be_unmarked(
    clerk_client: Client, clerk_crm: Crm, acme: int
) -> None:
    clerk_crm.perform(MarkCorporateOrLaborDonor(acme, marked=True))
    clerk_crm.update_contact(acme, {"kind": "person"})

    inspector = _inspector(clerk_client, acme)
    clerk_client.post(_mark_url(acme), {"marked": "false"})

    assert "Unmark as Corporate or labor Donor" in inspector
    assert "Mark as Corporate or labor Donor" not in inspector.replace("Unmark", "")
    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is False


def test_marking_a_contact_that_became_a_person_shows_why_it_was_refused(
    clerk_client: Client, clerk_crm: Crm, acme: int
) -> None:
    clerk_crm.update_contact(acme, {"kind": "person"})

    response = clerk_client.post(_mark_url(acme), {"marked": "true"})

    assert response.status_code == 409
    assert "Only an organization can be a Corporate or labor Donor." in response.text
    assert f'href="/contacts/{acme}/"' in response.text
    assert clerk_crm.perform(IsCorporateOrLaborDonor(acme)) is False
