"""The home page: links to the pages a signed-in user may open, grouped as the main menu groups
them, or a note that they have no Permissions; a sign-in link for a visitor.
"""

from __future__ import annotations

import re

from django.contrib.auth.models import User
from django.test import Client

from tests.test_site_header import menu_groups

NO_PERMISSIONS = "You have no Permissions yet. Ask an Admin to add you to a Group."


def home_groups(page: str) -> dict[str, dict[str, str]]:
    """Each group of links in the page's main content, as {heading: {href: label}}."""
    [content] = re.findall(r"<main\b.*?</main>", page, re.DOTALL)
    groups = re.findall(r"<h2[^>]*>([^<]+)</h2>\s*<ul [^>]*>(.*?)</ul>", content, re.DOTALL)
    return {
        heading: dict(re.findall(r'<a href="([^"]+)">([^<]+)</a>', links))
        for heading, links in groups
    }


def test_home_page_returns_a_page(client: Client) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "<title>Patron</title>" in response.text


def test_a_signed_in_user_sees_a_link_to_each_page_in_the_menu_groups(
    staff_client: Client,
) -> None:
    page = staff_client.get("/").text

    assert home_groups(page) == {
        "Contacts": {
            "/contacts/": "Find a Contact",
            "/contacts/new/": "Add a Contact",
            "/contacts/suggested-matches/": "Suggested matches",
        },
    }
    assert NO_PERMISSIONS not in page


def test_an_admin_sees_the_same_groups_as_the_main_menu_in_the_same_order(
    admin_client: Client,
) -> None:
    page = admin_client.get("/").text

    groups = home_groups(page)
    assert list(groups) == ["Contacts", "Admin"]
    assert groups == menu_groups(page)


def test_a_signed_in_user_with_no_permissions_is_told_to_ask_an_admin(
    client: Client, db: None
) -> None:
    client.force_login(User.objects.create_user(username="newcomer"))

    page = client.get("/").text

    assert NO_PERMISSIONS in page
    assert home_groups(page) == {}


def test_a_signed_out_visitor_sees_the_sign_in_link(client: Client) -> None:
    page = client.get("/").text

    assert '<a href="/accounts/login/">Sign in</a>' in page
    assert NO_PERMISSIONS not in page
