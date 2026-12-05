"""Smoke tests: the header of every signed-in page names the user, links the pages their
Permissions open, and signs them out.
"""

from __future__ import annotations

import re

from django.contrib.auth.models import User
from django.test import Client

ADMIN_LINKS = {
    "/contacts/": "Find a Contact",
    "/contacts/new/": "Add a Contact",
    "/contacts/suggested-matches/": "Suggested matches",
    "/contacts/import/": "Import a CSV file",
    "/setup/fields/": "Contact fields",
    "/access/roles/": "Roles",
    "/access/groups/": "Groups",
    "/access/invitations/": "Invitations",
    "/plugins/": "Plugins",
}
STAFF_LINKS = {
    "/contacts/": "Find a Contact",
    "/contacts/new/": "Add a Contact",
    "/contacts/suggested-matches/": "Suggested matches",
}
SIGN_OUT_FORM = '<form method="post" action="/accounts/logout/"'


def header_of(page: str) -> str:
    [header] = re.findall(r'<header class="site-header">.*?</header>', page, re.DOTALL)
    return header


def header_links(page: str) -> dict[str, str]:
    """Each link in the header's navigation, as {href: text}. No navigation means no links."""
    navigation = "".join(re.findall(r"<nav .*?</nav>", header_of(page), re.DOTALL))
    links = re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', navigation)
    return dict(links)


def test_an_admin_header_links_every_page_an_admin_can_use(admin_client: Client) -> None:
    page = admin_client.get("/contacts/").text

    assert header_links(page) == ADMIN_LINKS


def test_a_staff_header_links_only_the_contact_pages(staff_client: Client) -> None:
    page = staff_client.get("/contacts/").text

    assert header_links(page) == STAFF_LINKS


def test_a_user_without_permissions_gets_no_page_links(client: Client, db: None) -> None:
    client.force_login(User.objects.create_user(username="newcomer"))

    page = client.get("/").text

    assert "<nav" not in header_of(page)
    assert SIGN_OUT_FORM in header_of(page)


def test_the_header_marks_the_current_page(staff_client: Client) -> None:
    header = header_of(staff_client.get("/contacts/suggested-matches/").text)

    assert '<a href="/contacts/suggested-matches/" aria-current="page">' in header
    assert header.count("aria-current") == 1


def test_the_header_names_the_user_by_full_name_or_username(
    staff_client: Client, staff_user: User
) -> None:
    assert "staff" in header_of(staff_client.get("/").text)

    staff_user.first_name, staff_user.last_name = "Ana", "Reyes"
    staff_user.save()

    assert "Ana Reyes" in header_of(staff_client.get("/").text)


def test_the_header_sign_out_button_signs_the_user_out(staff_client: Client) -> None:
    header = header_of(staff_client.get("/").text)
    assert SIGN_OUT_FORM in header
    assert '<button type="submit">Sign out</button>' in header

    staff_client.post("/accounts/logout/")

    assert staff_client.get("/contacts/").status_code == 302


def test_a_signed_out_page_has_no_navigation_or_sign_out(client: Client, db: None) -> None:
    header = header_of(client.get("/accounts/login/").text)

    assert "<nav" not in header
    assert "Sign out" not in header
