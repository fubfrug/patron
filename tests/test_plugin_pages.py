"""Smoke tests: an Admin manages plugins on pages, and sees each warning before acting."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client
from pytest_django.fixtures import Settings

from patron.core.crm import Crm
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_manifest import parse_manifest


@pytest.fixture
def admin_client(client: Client, admin_user: User) -> Client:
    client.force_login(admin_user)
    return client


def test_staff_without_plugin_manage_cannot_open_the_plugin_pages(
    client: Client, staff_user: User
) -> None:
    client.force_login(staff_user)

    for path in ["/plugins/", "/plugins/widgets/", "/plugins/widgets/export/"]:
        response = client.get(path)
        assert response.status_code == 403
        assert "core:plugin.manage" in response.text


def test_the_plugins_page_lists_each_plugin_and_its_state(admin_client: Client) -> None:
    response = admin_client.get("/plugins/")

    assert response.status_code == 200
    assert "widgets" in response.text
    assert "not installed" in response.text


def test_the_plugins_page_shows_why_a_plugin_was_refused(
    admin_client: Client, settings: Settings
) -> None:
    [widgets] = settings.PATRON_PLUGINS
    settings.PATRON_PLUGINS = (replace(widgets, refusal="It supports versions 9."),)

    response = admin_client.get("/plugins/")

    assert "It supports versions 9." in response.text


def test_the_install_page_warns_before_a_third_party_feature_plugin_installs(
    admin_client: Client, admin_crm: Crm
) -> None:
    page = admin_client.get("/plugins/widgets/")

    assert "can read and change all data" in page.text
    refused = admin_client.post("/plugins/widgets/install/", {})
    assert "can read and change all data" in refused.text
    assert admin_crm.get_plugin("widgets").state == "not installed"

    admin_client.post("/plugins/widgets/install/", {"accept_full_access": "on"})

    assert admin_crm.get_plugin("widgets").state == "enabled"


def test_an_admin_disables_and_enables_a_plugin(admin_client: Client, admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    admin_client.post("/plugins/widgets/disable/")
    assert admin_crm.get_plugin("widgets").state == "disabled"

    admin_client.post("/plugins/widgets/enable/")
    assert admin_crm.get_plugin("widgets").state == "enabled"


def test_the_remove_form_warns_about_retention_and_offers_an_export(
    admin_client: Client, admin_crm: Crm
) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    page = admin_client.get("/plugins/widgets/")

    assert "Retention law may require you to keep" in page.text
    assert "Keep widget records for two years" in page.text
    assert "/plugins/widgets/export/" in page.text


def test_the_export_downloads_as_a_json_file(admin_client: Client, admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    response = admin_client.get("/plugins/widgets/export/")

    assert response["Content-Type"] == "application/json"
    assert response["Content-Disposition"] == 'attachment; filename="widgets-export.json"'
    assert json.loads(response.content) == []


def test_removing_needs_the_warning_accepted(admin_client: Client, admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    refused = admin_client.post("/plugins/widgets/remove/", {})
    assert "deletes all of its data" in refused.text
    assert admin_crm.get_plugin("widgets").state == "enabled"

    admin_client.post("/plugins/widgets/remove/", {"accept_data_loss": "on"})

    assert admin_crm.get_plugin("widgets").state == "not installed"


def test_the_roles_page_shows_a_notice_and_an_admin_dismisses_it(
    admin_client: Client, admin_crm: Crm, settings: Settings
) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)
    reader = next(role for role in admin_crm.list_roles() if role.name == "Widget reader")
    admin_crm.clone_role(reader.id, name="Our widget reader")
    [widgets] = settings.PATRON_PLUGINS
    manifest = replace(
        widgets.manifest,
        permissions={**widgets.manifest.permissions, "widgets:widget.audit": "Audit widgets"},
        preset_roles={"Widget reader": ("widgets:widget.read", "widgets:widget.audit")},
    )
    settings.PATRON_PLUGINS = (replace(widgets, manifest=manifest),)
    call_command("sync_plugins")
    [notice] = admin_crm.list_notices()

    page = admin_client.get("/access/roles/")
    assert "Our widget reader does not have it" in page.text

    admin_client.post(f"/access/notices/{notice.id}/dismiss/")
    assert admin_crm.list_notices() == []


def test_the_role_form_offers_an_installed_plugins_permissions(
    admin_client: Client, admin_crm: Crm
) -> None:
    assert "widgets:widget.read" not in admin_client.get("/access/roles/new/").text

    admin_crm.install_plugin("widgets", accept_full_access=True)

    assert "widgets:widget.read" in admin_client.get("/access/roles/new/").text


def test_the_plugin_page_says_when_a_restart_starts_the_plugin(
    admin_client: Client, admin_crm: Crm, settings: Settings
) -> None:
    manifest = parse_manifest('name = "gizmos"\nkind = "feature"\ncontract_versions = [1]')
    settings.PATRON_PLUGINS = (
        *settings.PATRON_PLUGINS,
        DiscoveredPlugin("gizmos", "gizmos", manifest, ""),
    )
    admin_crm.install_plugin("gizmos", accept_full_access=True)

    assert "Restart Patron to start this plugin" in admin_client.get("/plugins/gizmos/").text


def test_a_dependency_refusal_shows_on_the_page_and_changes_nothing(
    admin_client: Client, admin_crm: Crm, settings: Settings
) -> None:
    manifest = parse_manifest(
        'name = "gizmos"\nkind = "feature"\ncontract_versions = [1]\nrequires = ["widgets"]'
    )
    settings.PATRON_PLUGINS = (
        *settings.PATRON_PLUGINS,
        DiscoveredPlugin("gizmos", "patron.gizmos", manifest, ""),
    )
    admin_crm.install_plugin("widgets", accept_full_access=True)
    admin_crm.install_plugin("gizmos")

    refused = admin_client.post("/plugins/widgets/disable/")

    assert refused.status_code == 200
    assert "The plugin gizmos requires it" in refused.text
    assert admin_crm.get_plugin("widgets").state == "enabled"

    admin_crm.disable_plugin("gizmos")
    admin_crm.disable_plugin("widgets")
    refused = admin_client.post("/plugins/gizmos/enable/")

    assert refused.status_code == 200
    assert "Install and enable widgets first" in refused.text
    assert admin_crm.get_plugin("gizmos").state == "disabled"
