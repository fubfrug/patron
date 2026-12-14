"""Smoke tests: staff search Contacts on a page that works on a phone."""

from __future__ import annotations

from django.contrib.auth.models import User
from django.test import Client

from patron.core.contact_search import SEARCH_RESULT_LIMIT
from patron.core.crm import Crm

PHONE_VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'


def test_the_search_page_lists_matches_with_how_to_greet_them(
    staff_client: Client, crm: Crm
) -> None:
    maria = crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "form_of_address": "Judge Ortega",
            "phone": "817-555-0100",
        }
    )
    crm.create_contact({"kind": "person", "name": "Bob Smith"})

    response = staff_client.get("/contacts/", {"q": "ortega"})

    assert response.status_code == 200
    assert f'href="/contacts/{maria.id}/?q=ortega"' in response.text
    assert "Judge Ortega" in response.text
    assert 'href="tel:817-555-0100"' in response.text
    assert "Bob Smith" not in response.text
    assert 'value="ortega"' in response.text


def test_the_search_page_says_when_nothing_matches(staff_client: Client) -> None:
    response = staff_client.get("/contacts/", {"q": "Zelda"})

    assert "No Contacts match" in response.text


def test_the_search_page_says_when_more_matches_are_not_shown(
    staff_client: Client, crm: Crm
) -> None:
    few = staff_client.get("/contacts/", {"q": "ortega"})
    for number in range(SEARCH_RESULT_LIMIT):
        crm.create_contact({"kind": "person", "name": f"Ortega {number:03d}"})

    many = staff_client.get("/contacts/", {"q": "ortega"})

    assert "Only the first" not in few.text
    assert f"Only the first {SEARCH_RESULT_LIMIT} matches are shown." in many.text


def test_the_search_page_with_no_query_shows_only_the_search_box(staff_client: Client) -> None:
    response = staff_client.get("/contacts/")

    assert response.status_code == 200
    assert 'type="search"' in response.text
    assert "No Contacts match" not in response.text


def test_the_search_page_fits_a_phone(staff_client: Client) -> None:
    response = staff_client.get("/contacts/", {"q": "Maria"})

    assert PHONE_VIEWPORT in response.text


def test_the_search_page_needs_the_read_permission(client: Client, db: None) -> None:
    client.force_login(User.objects.create_user(username="outsider"))

    assert client.get("/contacts/", {"q": "Maria"}).status_code == 403


def test_the_search_page_requires_sign_in(client: Client, db: None) -> None:
    response = client.get("/contacts/")

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_the_home_page_links_to_search(staff_client: Client) -> None:
    assert 'href="/contacts/"' in staff_client.get("/").text
