"""Smoke tests: the main menu of every signed-in page names the user, links the pages their
Permissions open in groups with icons, collapses to an icon rail, and signs them out.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.site_navigation import PAGES, MenuPage, register_menu_page

ADMIN_GROUPS = {
    "Contacts": {
        "/contacts/": "Find a Contact",
        "/contacts/new/": "Add a Contact",
        "/contacts/suggested-matches/": "Suggested matches",
        "/contacts/import/": "Import a CSV file",
    },
    "Admin": {
        "/setup/fields/": "Contact fields",
        "/access/roles/": "Roles",
        "/access/groups/": "Groups",
        "/access/invitations/": "Invitations",
        "/plugins/": "Plugins",
    },
}
STAFF_GROUPS = {
    "Contacts": {
        "/contacts/": "Find a Contact",
        "/contacts/new/": "Add a Contact",
        "/contacts/suggested-matches/": "Suggested matches",
    },
}
SIGN_OUT_FORM = '<form method="post" action="/accounts/logout/"'
ICONS = Path(__file__).resolve().parent.parent / "patron" / "templates" / "icons"


def menu_of(page: str) -> str:
    [menu] = re.findall(r'<header class="main-menu">.*?</header>', page, re.DOTALL)
    return menu


def menu_groups(page: str) -> dict[str, dict[str, str]]:
    """Each group of the main menu, as {heading: {href: label}}. No navigation means no groups."""
    navigation = "".join(re.findall(r"<nav .*?</nav>", menu_of(page), re.DOTALL))
    groups = re.findall(
        r'<p class="menu-group" id="[^"]+">([^<]+)</p>\s*<ul [^>]*>(.*?)</ul>',
        navigation,
        re.DOTALL,
    )
    return {
        heading: dict(re.findall(r'<a href="([^"]+)" aria-label="([^"]+)"', links))
        for heading, links in groups
    }


def test_an_admin_menu_groups_every_page_an_admin_can_use(admin_client: Client) -> None:
    page = admin_client.get("/contacts/").text

    assert menu_groups(page) == ADMIN_GROUPS


def test_a_staff_menu_links_only_the_contact_pages(staff_client: Client) -> None:
    page = staff_client.get("/contacts/").text

    assert menu_groups(page) == STAFF_GROUPS


def test_a_collapsed_menu_link_keeps_its_label(staff_client: Client) -> None:
    """The label is the link's name and tooltip, so it stays when the rail hides the text."""
    menu = menu_of(staff_client.get("/").text)

    link = re.search(r'<a href="/contacts/new/"[^>]*>(.*?)</a>', menu, re.DOTALL)
    assert link is not None
    assert 'aria-label="Add a Contact"' in link.group(0)
    assert 'title="Add a Contact"' in link.group(0)
    assert '<svg class="icon"' in link.group(1)
    assert 'aria-hidden="true"' in link.group(1)


def test_each_menu_page_has_its_own_icon_template() -> None:
    icons = [page.icon for page in PAGES]

    assert len(set(icons)) == len(icons)
    for icon in icons:
        assert (ICONS / f"{icon}.html").is_file(), icon


def test_the_collapse_button_says_whether_the_menu_is_open(staff_client: Client) -> None:
    menu = menu_of(staff_client.get("/").text)

    button = re.search(r'<button type="button" class="menu-toggle"[^>]*>', menu)
    assert button is not None
    assert 'aria-expanded="true"' in button.group(0)
    assert 'aria-controls="main-menu-body"' in button.group(0)
    assert 'id="main-menu-body"' in menu


def test_the_base_template_has_one_small_script_that_remembers_the_menu(
    staff_client: Client,
) -> None:
    page = staff_client.get("/").text

    scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", page, re.DOTALL)
    assert len(scripts) == 1
    assert "localStorage" in scripts[0]
    assert "aria-expanded" in scripts[0]
    assert "<script src" not in page


def test_a_user_without_permissions_gets_no_page_links(client: Client, db: None) -> None:
    client.force_login(User.objects.create_user(username="newcomer"))

    menu = menu_of(client.get("/").text)

    assert "<nav" not in menu
    assert SIGN_OUT_FORM in menu


def test_the_menu_marks_the_current_page(staff_client: Client) -> None:
    menu = menu_of(staff_client.get("/contacts/suggested-matches/").text)

    current = re.findall(r'<a href="([^"]+)"[^>]*aria-current="page"', menu)
    assert current == ["/contacts/suggested-matches/"]


def test_the_menu_names_the_user_by_full_name_or_username(
    staff_client: Client, staff_user: User
) -> None:
    assert "staff" in menu_of(staff_client.get("/").text)

    staff_user.first_name, staff_user.last_name = "Ana", "Reyes"
    staff_user.save()

    assert "Ana Reyes" in menu_of(staff_client.get("/").text)


def test_the_menu_sign_out_button_signs_the_user_out(staff_client: Client) -> None:
    menu = menu_of(staff_client.get("/").text)
    assert SIGN_OUT_FORM in menu
    assert "Sign out" in menu

    staff_client.post("/accounts/logout/")

    assert staff_client.get("/contacts/").status_code == 302


def test_a_signed_out_page_has_no_navigation_or_sign_out(client: Client, db: None) -> None:
    page = client.get("/accounts/login/").text
    menu = menu_of(page)

    assert "<nav" not in menu
    assert "Sign out" not in menu
    assert "<script" not in page


@pytest.mark.parametrize(
    ("url_name", "permission", "message"),
    [
        ("donations:shelf", "core:contact.read", "needs a donations: Permission"),
        ("shelf", "donations:donation.read", "Name the menu page donations:"),
    ],
)
def test_a_plugin_menu_page_stays_inside_its_plugin(
    url_name: str, permission: str, message: str
) -> None:
    page = MenuPage("Shelf", url_name, "box", "Donations", permission)

    with pytest.raises(ValueError, match=message):
        register_menu_page("donations", page)


def test_a_plugin_menu_link_draws_the_plugin_s_own_icon(client: Client, clerk_user: User) -> None:
    client.force_login(clerk_user)

    menu = menu_of(client.get("/contacts/").text)

    [link] = re.findall(r'<a href="/donations/deposit-batches/".*?</a>', menu, re.DOTALL)
    assert '<svg class="icon"' in link
    assert "M11.12 2.198" in link
