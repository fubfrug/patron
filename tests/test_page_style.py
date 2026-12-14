"""Smoke tests: every page shares one look, from one base template and one stylesheet."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import URLResolver, get_resolver
from pytest_django.fixtures import Settings

from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm
from patron.donations.commands import DonationRecord, RecordDonation
from patron.donations.deposit_batch_commands import CreateDepositBatch, DepositBatchRecord
from tests.test_ldap_sign_in import LDAP_SETTINGS
from tests.test_site_header import ADMIN_GROUPS, menu_groups

STYLESHEET_LINK = '<link rel="stylesheet" href="/static/patron.css">'

# Each URL name a page answers a GET with, and the path the smoke test opens for it. `{contact}`,
# `{role}`, `{group}`, `{donation}`, and `{batch}` stand for records that the test creates.
SIGNED_IN_PAGES = {
    "home": "/",
    "two_step": "/accounts/two-step/",
    "search": "/contacts/?q=Maria",
    "new_contact": "/contacts/new/",
    "csv_import": "/contacts/import/",
    "suggested_matches": "/contacts/suggested-matches/",
    "contact": "/contacts/{contact}/",
    "contact_notes": "/contacts/{contact}/notes/",
    "contact_relationships": "/contacts/{contact}/relationships/",
    "edit_contact": "/contacts/{contact}/edit/",
    "new_relationship": "/contacts/{contact}/relationships/new/?q=Maria",
    "merge_contacts": "/contacts/{contact}/merge/?q=Maria",
    "erase_contact": "/contacts/{contact}/erase/",
    "roles": "/access/roles/",
    "new_role": "/access/roles/new/",
    "role": "/access/roles/{role}/",
    "groups": "/access/groups/",
    "new_group": "/access/groups/new/",
    "group": "/access/groups/{group}/",
    "contact_fields": "/setup/fields/",
    "contact_layout": "/setup/layout/person/",
    "plugins": "/plugins/",
    "plugin": "/plugins/widgets/",
    "invitations": "/access/invitations/",
    "donations:contact_donations": "/donations/contacts/{contact}/",
    "donations:record_donation": "/donations/contacts/{contact}/new/",
    "donations:joint_check": "/donations/contacts/{contact}/joint-check/",
    "donations:deposit_batches": "/donations/deposit-batches/",
    "donations:deposit_batch": "/donations/deposit-batches/{batch}/",
    "donations:donation": "/donations/{donation}/",
    "donations:record_refund": "/donations/{donation}/refund/",
    "donations:void_donation": "/donations/{donation}/void/",
}
# The Donations preset Roles the Admin joins, so every Donations page opens for them.
DONATIONS_PRESETS = {"Donations clerk", "Comptroller"}
# The status of each is 200, except a wrong invitation link, which answers 404 with a page.
SIGNED_OUT_PAGES = {
    "login": ("/accounts/login/", 200),
    "ldap_sign_in": ("/accounts/ldap/", 200),
    "accept_invitation": ("/accounts/invitation/no-such-token/", 404),
}
# URL names that never answer a GET with a page of their own, and why.
NOT_PAGES = {
    "logout": "takes a POST and redirects",
    "sign_in_code": "needs a sign-in in progress; test_two_step renders it",
    "oidc_start": "redirects to the sign-in provider",
    "oidc_callback": "redirects after the sign-in provider answers",
    "csv_import_dry_run": "takes a POST; test_csv_import_page renders it",
    "csv_import_confirm": "takes a POST",
    "resolve_suggested_match": "takes a POST",
    "add_tag": "takes a POST",
    "remove_tag": "takes a POST",
    "remove_relationship": "takes a POST",
    "clone_role": "takes a POST",
    "sensitive_fields": "takes a POST",
    "dismiss_notice": "takes a POST",
    "install_plugin": "takes a POST",
    "disable_plugin": "takes a POST",
    "enable_plugin": "takes a POST",
    "remove_plugin": "takes a POST",
    "export_plugin": "downloads a file",
    "donations:mark_corporate_or_labor_donor": "takes a POST",
    "donations:add_to_deposit_batch": "takes a POST; test_deposit_batch_pages renders its errors",
    "donations:remove_from_deposit_batch": "takes a POST",
}

# The Admin here also records Donations, so the menu has the Donations group too.
ADMIN_MENU = {
    **ADMIN_GROUPS,
    "Donations": {"/donations/deposit-batches/": "Deposit batches"},
}


# The patron package's templates. A panel, a tab, a pane, a part, or an icon is included by a page,
# not a page of its own.
PATRON_ROOT = Path(__file__).resolve().parent.parent / "patron"
NOT_PAGE_TEMPLATES = {"base.html"}
PART_SUFFIXES = ("_panel.html", "_tab.html", "_pane.html", "_part.html")


def page_templates() -> list[Path]:
    templates = sorted(PATRON_ROOT.glob("**/templates/**/*.html"))
    return [
        path
        for path in templates
        if path.name not in NOT_PAGE_TEMPLATES
        and not path.name.endswith(PART_SUFFIXES)
        and path.parent.name != "icons"
    ]


@pytest.fixture
def maria(admin_crm: Crm) -> ContactRecord:
    return admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})


@pytest.fixture
def admin_records_donations(
    admin_crm: Crm, admin_user: User, maria: ContactRecord, donations_installed: None
) -> DonationRecord:
    """Let the Admin open the Donations pages too, so the smoke test reaches every page.

    Return a Donation from Maria for the pages that show one.
    """
    presets = [role for role in admin_crm.list_roles() if role.name in DONATIONS_PRESETS]
    role_ids = [role.id for role in presets]
    admin_crm.create_group("Donations clerks", role_ids=role_ids, member_ids=[admin_user.id])
    return admin_crm.perform(RecordDonation(maria.id, date(2026, 3, 2), Decimal("20"), "cash"))


@pytest.fixture
def batch(admin_crm: Crm, admin_records_donations: DonationRecord) -> DepositBatchRecord:
    return admin_crm.perform(CreateDepositBatch(date(2026, 3, 6)))


def _url_names(resolver: URLResolver, prefix: str = "") -> set[str]:
    """Every URL name the resolver reverses, a plugin's with its namespace, as `donations:...`."""
    names = {f"{prefix}{name}" for name in resolver.reverse_dict if isinstance(name, str)}
    for namespace, (_, nested) in resolver.namespace_dict.items():
        names |= _url_names(nested, f"{prefix}{namespace}:")
    return names


def test_the_smoke_test_covers_every_url_name() -> None:
    names = _url_names(get_resolver())

    assert names == {*SIGNED_IN_PAGES, *SIGNED_OUT_PAGES, *NOT_PAGES}


def test_every_page_template_extends_the_base() -> None:
    """Some pages render only after a POST or mid sign-in, so check every page template too."""
    templates = page_templates()

    names = {path.name for path in templates}
    assert {"sign_in_code.html", "csv_import_report.html", "404.html"} <= names
    for path in templates:
        assert path.read_text().startswith('{% extends "base.html" %}'), path


@pytest.mark.parametrize("name", sorted(SIGNED_IN_PAGES))
def test_each_signed_in_page_links_the_stylesheet(
    name: str,
    admin_client: Client,
    admin_crm: Crm,
    maria: ContactRecord,
    admin_records_donations: DonationRecord,
    batch: DepositBatchRecord,
) -> None:
    [role] = admin_crm.list_roles()[:1]
    [group] = admin_crm.list_groups()[:1]
    path = SIGNED_IN_PAGES[name].format(
        contact=maria.id,
        role=role.id,
        group=group.id,
        donation=admin_records_donations.id,
        batch=batch.id,
    )

    response = admin_client.get(path)

    assert response.status_code == 200
    assert response.text.count(STYLESHEET_LINK) == 1


@pytest.mark.parametrize("name", sorted(SIGNED_OUT_PAGES))
def test_each_signed_out_page_links_the_stylesheet(
    name: str, client: Client, db: None, settings: Settings
) -> None:
    settings.LDAP = LDAP_SETTINGS
    path, status = SIGNED_OUT_PAGES[name]

    response = client.get(path)

    assert response.status_code == status
    assert response.text.count(STYLESHEET_LINK) == 1


def test_the_app_serves_the_stylesheet(client: Client, db: None) -> None:
    response = client.get("/static/patron.css")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/css")
    assert b"color-scheme" in b"".join(response.streaming_content)


def test_the_404_page_shares_the_look(staff_client: Client) -> None:
    response = staff_client.get("/no-such-page/")

    assert response.status_code == 404
    assert response.text.count(STYLESHEET_LINK) == 1
    assert "<h1>Page not found</h1>" in response.text


def test_the_403_page_shares_the_look(staff_client: Client) -> None:
    response = staff_client.get("/plugins/")

    assert response.status_code == 403
    assert response.text.count(STYLESHEET_LINK) == 1
    assert "<h1>Permission denied</h1>" in response.text


@pytest.mark.parametrize("name", sorted(SIGNED_IN_PAGES))
def test_each_signed_in_page_renders_with_the_menu(
    name: str,
    admin_client: Client,
    admin_crm: Crm,
    maria: ContactRecord,
    admin_records_donations: DonationRecord,
    batch: DepositBatchRecord,
) -> None:
    [role] = admin_crm.list_roles()[:1]
    [group] = admin_crm.list_groups()[:1]
    path = SIGNED_IN_PAGES[name].format(
        contact=maria.id,
        role=role.id,
        group=group.id,
        donation=admin_records_donations.id,
        batch=batch.id,
    )

    page = admin_client.get(path).text

    assert menu_groups(page) == ADMIN_MENU


# The color tokens of docs/design/design-language.md, as (light, dark).
COLOR_TOKENS = {
    "page": ("#ffffff", "#141518"),
    "pane": ("#f6f5f1", "#1c1e22"),
    "selected": ("#e9e6dc", "#2a2c31"),
    "text": ("#17191e", "#ecebe6"),
    "muted": ("#5c5f66", "#a8a59c"),
    "rule": ("#e2dfd6", "#2f3238"),
    "control": ("#8a8d94", "#7d8089"),
    "accent": ("#0b57d0", "#8db4ff"),
    "on-accent": ("#ffffff", "#0d1420"),
    "success": ("#14613a", "#7fd1a1"),
    "danger": ("#a3261c", "#ffb4ab"),
    "notice": ("#fdf3e4", "#3a2a12"),
    "notice-text": ("#5a3307", "#f5d9b0"),
    "nav": ("#17191e", "#0c0d10"),
    "nav-text": ("#c9c6bd", "#c9c6bd"),
}
STYLESHEET = PATRON_ROOT / "static" / "patron.css"


@pytest.mark.parametrize("token", sorted(COLOR_TOKENS))
def test_the_stylesheet_defines_each_color_token_for_light_and_dark(token: str) -> None:
    light, dark = COLOR_TOKENS[token]

    assert f"--{token}: light-dark({light}, {dark});" in STYLESHEET.read_text()


def test_the_stylesheet_uses_only_its_color_tokens() -> None:
    """A hex color outside the token block would not follow light and dark mode."""
    stylesheet = STYLESHEET.read_text()
    [tokens, rules] = stylesheet.split("/* End of the color tokens. */")

    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", rules)
    assert not re.search(r"\b(rgb|hsl|oklch)a?\(", rules)


def test_no_page_loads_a_file_from_another_site() -> None:
    sources = [*page_templates(), PATRON_ROOT / "templates" / "base.html", STYLESHEET]

    for path in sources:
        text = path.read_text()
        assert not re.search(r"(src|href)=\"(https?:)?//", text), path
        assert not re.search(r"url\(\s*[\"']?(https?:)?//", text), path
        assert "@import" not in text, path


def test_patron_serves_figtree_with_its_license(client: Client, db: None) -> None:
    fonts = PATRON_ROOT / "static" / "fonts"
    stylesheet = STYLESHEET.read_text()

    assert "Figtree" in (fonts / "OFL.txt").read_text()
    for font in sorted(fonts.glob("*.woff2")):
        assert f'url("fonts/{font.name}")' in stylesheet
        response = client.get(f"/static/fonts/{font.name}")
        assert response.status_code == 200
    assert 'font-family: "Figtree", system-ui' in stylesheet
