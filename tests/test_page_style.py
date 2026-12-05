"""Smoke tests: every page shares one look, from one base template and one stylesheet."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.test import Client
from django.urls import get_resolver
from pytest_django.fixtures import Settings

from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm
from tests.test_ldap_sign_in import LDAP_SETTINGS

STYLESHEET_LINK = '<link rel="stylesheet" href="/static/patron.css">'

# Each URL name a page answers a GET with, and the path the smoke test opens for it. `{contact}`,
# `{role}`, and `{group}` stand for records that the test creates.
SIGNED_IN_PAGES = {
    "home": "/",
    "two_step": "/accounts/two-step/",
    "search": "/contacts/?q=Maria",
    "new_contact": "/contacts/new/",
    "csv_import": "/contacts/import/",
    "suggested_matches": "/contacts/suggested-matches/",
    "contact": "/contacts/{contact}/",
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
}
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
    "add_note": "takes a POST",
    "clone_role": "takes a POST",
    "sensitive_fields": "takes a POST",
    "dismiss_notice": "takes a POST",
    "install_plugin": "takes a POST",
    "disable_plugin": "takes a POST",
    "enable_plugin": "takes a POST",
    "remove_plugin": "takes a POST",
    "export_plugin": "downloads a file",
}


# The patron package's templates. A panel is a part that a page includes, not a page.
TEMPLATE_ROOT = Path(__file__).resolve().parent.parent / "patron"
NOT_PAGE_TEMPLATES = {"base.html"}


def page_templates() -> list[Path]:
    templates = sorted(TEMPLATE_ROOT.glob("**/templates/**/*.html"))
    return [
        path
        for path in templates
        if path.name not in NOT_PAGE_TEMPLATES and not path.name.endswith("_panel.html")
    ]


@pytest.fixture
def maria(admin_crm: Crm) -> ContactRecord:
    return admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})


def test_the_smoke_test_covers_every_url_name() -> None:
    names = {name for name in get_resolver().reverse_dict if isinstance(name, str)}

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
    name: str, admin_client: Client, admin_crm: Crm, maria: ContactRecord
) -> None:
    [role] = admin_crm.list_roles()[:1]
    [group] = admin_crm.list_groups()[:1]
    path = SIGNED_IN_PAGES[name].format(contact=maria.id, role=role.id, group=group.id)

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
