"""Seam 1: an Admin installs, disables, enables, exports, and removes a plugin through `Crm`.

The widgets test plugin stands in for a real Feature plugin. It is third-party, because its
package sits outside `patron`.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from pytest_django.fixtures import Settings

from patron.core.crm import Crm, NotFoundError, PermissionDeniedError
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_manifest import parse_manifest
from patron.core.plugin_registry import find_plugin
from tests.widgets_plugin.models import Widget, WidgetLabel, WidgetShelf
from tests.widgets_plugin.widgets import add_widget, widget_names


@pytest.fixture
def member(db: None) -> User:
    return User.objects.create_user(username="member")


def install_widgets(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)


def give_widget_editor(admin_crm: Crm, user: User) -> Crm:
    editor = next(role for role in admin_crm.list_roles() if role.name == "Widget editor")
    group_name = f"Widget editors for {user.username}"
    admin_crm.create_group(group_name, role_ids=[editor.id], member_ids=[user.id])
    return Crm(user)


def add_plugin(settings: Settings, plugin: DiscoveredPlugin) -> None:
    settings.PATRON_PLUGINS = (*settings.PATRON_PLUGINS, plugin)


def test_the_plugins_list_shows_a_discovered_plugin_as_not_installed(admin_crm: Crm) -> None:
    [widgets] = [status for status in admin_crm.list_plugins() if status.name == "widgets"]

    assert widgets.name == "widgets"
    assert widgets.state == "not installed"
    assert widgets.needs_full_access_warning is True


def test_installing_a_third_party_feature_plugin_needs_the_warning_accepted(
    admin_crm: Crm,
) -> None:
    with pytest.raises(ValidationError, match="can read and change all data"):
        admin_crm.install_plugin("widgets")

    assert admin_crm.get_plugin("widgets").state == "not installed"


def test_an_installed_plugin_is_enabled_and_its_preset_roles_appear(admin_crm: Crm) -> None:
    install_widgets(admin_crm)

    assert admin_crm.get_plugin("widgets").state == "enabled"
    presets = {role.name: role for role in admin_crm.list_roles() if role.is_preset}
    assert presets["Widget reader"].permissions == ["widgets:widget.read"]
    assert set(presets["Widget editor"].permissions) == {
        "widgets:widget.read",
        "widgets:widget.write",
        "core:contact.read",
    }


def test_a_plugin_preset_role_is_read_only(admin_crm: Crm) -> None:
    install_widgets(admin_crm)
    reader = next(role for role in admin_crm.list_roles() if role.name == "Widget reader")

    with pytest.raises(ValidationError, match="read-only"):
        admin_crm.update_role(
            reader.id, name="Widget reader", permissions=[], requires_two_step=False
        )


def test_a_first_party_feature_plugin_installs_with_no_warning(
    admin_crm: Crm, settings: Settings
) -> None:
    manifest = parse_manifest('name = "gizmos"\nkind = "feature"\ncontract_versions = [1]')
    add_plugin(settings, DiscoveredPlugin("gizmos", "patron.gizmos", manifest, ""))

    assert admin_crm.get_plugin("gizmos").needs_full_access_warning is False
    admin_crm.install_plugin("gizmos")

    assert admin_crm.get_plugin("gizmos").state == "enabled"


def test_an_integration_plugin_installs_with_no_full_access_warning(
    admin_crm: Crm, settings: Settings
) -> None:
    manifest = parse_manifest('name = "syncer"\nkind = "integration"\ncontract_versions = [1]')
    add_plugin(settings, DiscoveredPlugin("syncer", "syncer", manifest, ""))

    assert admin_crm.get_plugin("syncer").needs_full_access_warning is False
    admin_crm.install_plugin("syncer")

    assert admin_crm.get_plugin("syncer").state == "enabled"


def test_a_refused_plugin_cannot_be_installed(admin_crm: Crm, settings: Settings) -> None:
    add_plugin(settings, DiscoveredPlugin("broken", "broken", None, "kind must be feature"))

    assert admin_crm.get_plugin("broken").refusal == "kind must be feature"
    with pytest.raises(ValidationError, match="kind must be feature"):
        admin_crm.install_plugin("broken", accept_full_access=True)


def test_an_unknown_plugin_is_not_found(admin_crm: Crm) -> None:
    with pytest.raises(NotFoundError):
        admin_crm.install_plugin("nothing", accept_full_access=True)


def test_a_plugin_cannot_be_installed_twice(admin_crm: Crm) -> None:
    install_widgets(admin_crm)

    with pytest.raises(ValidationError, match="already installed"):
        install_widgets(admin_crm)


def test_a_plugin_waits_for_the_plugins_it_requires(admin_crm: Crm, settings: Settings) -> None:
    manifest = parse_manifest(
        'name = "gizmos"\nkind = "feature"\ncontract_versions = [1]\nrequires = ["widgets"]'
    )
    add_plugin(settings, DiscoveredPlugin("gizmos", "patron.gizmos", manifest, ""))

    with pytest.raises(ValidationError, match="Install and enable widgets first"):
        admin_crm.install_plugin("gizmos")
    install_widgets(admin_crm)
    admin_crm.install_plugin("gizmos")

    with pytest.raises(ValidationError, match="gizmos requires it"):
        admin_crm.disable_plugin("widgets")
    with pytest.raises(ValidationError, match="gizmos requires it"):
        admin_crm.remove_plugin("widgets", accept_data_loss=True)


def test_only_an_actor_with_plugin_manage_can_manage_plugins(crm: Crm) -> None:
    for attempt in [
        crm.list_plugins,
        lambda: crm.install_plugin("widgets", accept_full_access=True),
        lambda: crm.disable_plugin("widgets"),
        lambda: crm.enable_plugin("widgets"),
        lambda: crm.export_plugin_data("widgets"),
        lambda: crm.remove_plugin("widgets", accept_data_loss=True),
    ]:
        with pytest.raises(PermissionDeniedError, match="core:plugin.manage"):
            attempt()


def test_a_plugin_permission_grants_nothing_until_the_plugin_is_installed(
    admin_crm: Crm,
) -> None:
    with pytest.raises(ValidationError, match="Unknown Permissions: widgets:widget.read"):
        admin_crm.create_role("Widget fan", ["widgets:widget.read"])


def test_disabling_a_plugin_keeps_its_data_and_enabling_restores_it(
    admin_crm: Crm, member: User
) -> None:
    install_widgets(admin_crm)
    editor = give_widget_editor(admin_crm, member)
    add_widget(editor, "Sprocket")

    admin_crm.disable_plugin("widgets")

    assert admin_crm.get_plugin("widgets").state == "disabled"
    assert "widgets:widget.read" not in editor.permissions()
    with pytest.raises(PermissionDeniedError):
        widget_names(editor)

    admin_crm.enable_plugin("widgets")

    assert widget_names(editor) == ["Sprocket"]


def test_removing_a_plugin_needs_the_retention_warning_accepted(
    admin_crm: Crm, member: User
) -> None:
    install_widgets(admin_crm)
    add_widget(give_widget_editor(admin_crm, member), "Sprocket")

    with pytest.raises(ValidationError, match="Keep widget records for two years"):
        admin_crm.remove_plugin("widgets")

    assert admin_crm.get_plugin("widgets").state == "enabled"


def test_an_export_holds_the_plugins_data(admin_crm: Crm, member: User) -> None:
    install_widgets(admin_crm)
    add_widget(give_widget_editor(admin_crm, member), "Sprocket")

    exported = json.loads(admin_crm.export_plugin_data("widgets"))

    assert [(row["model"], row["fields"]) for row in exported] == [
        ("widgets.widget", {"name": "Sprocket", "shelf": None, "contact": None})
    ]


def test_removing_a_plugin_deletes_its_data_its_presets_and_its_permissions(
    admin_crm: Crm, member: User
) -> None:
    install_widgets(admin_crm)
    add_widget(give_widget_editor(admin_crm, member), "Sprocket")
    editor = next(role for role in admin_crm.list_roles() if role.name == "Widget editor")
    clone = admin_crm.clone_role(editor.id, name="Our widget editor")

    admin_crm.remove_plugin("widgets", accept_data_loss=True)

    assert admin_crm.get_plugin("widgets").state == "not installed"
    assert "Widget editor" not in {role.name for role in admin_crm.list_roles()}
    assert admin_crm.get_role(clone.id).permissions == ["core:contact.read"]
    install_widgets(admin_crm)
    assert widget_names(give_widget_editor(admin_crm, User.objects.create_user("new"))) == []


def test_removing_a_plugin_deletes_rows_whatever_their_links_protect_or_cascade(
    admin_crm: Crm,
) -> None:
    """Labels protect widgets and their parent label, and a shelf cascades to its widgets."""
    install_widgets(admin_crm)
    shelf = WidgetShelf.objects.create(name="Top")
    widget = Widget.objects.create(name="Sprocket", shelf=shelf)
    parent = WidgetLabel.objects.create(widget=widget, text="Fragile")
    WidgetLabel.objects.create(widget=widget, parent=parent, text="Glass")

    admin_crm.remove_plugin("widgets", accept_data_loss=True)

    assert admin_crm.get_plugin("widgets").state == "not installed"
    assert not WidgetLabel.objects.exists()
    assert not Widget.objects.exists()
    assert not WidgetShelf.objects.exists()


def test_an_upgrade_that_adds_a_permission_to_a_cloned_preset_raises_a_notice(
    admin_crm: Crm, settings: Settings
) -> None:
    install_widgets(admin_crm)
    reader = next(role for role in admin_crm.list_roles() if role.name == "Widget reader")
    clone = admin_crm.clone_role(reader.id, name="Our widget reader")

    upgrade_widgets(settings, reader_permissions=["widgets:widget.read", "widgets:widget.audit"])
    call_command("sync_plugins")

    assert admin_crm.get_role(reader.id).permissions == [
        "widgets:widget.audit",
        "widgets:widget.read",
    ]
    assert admin_crm.get_role(clone.id).permissions == ["widgets:widget.read"]
    [notice] = admin_crm.list_notices()
    assert "Widget reader" in notice.message
    assert "widgets:widget.audit" in notice.message
    assert "Our widget reader" in notice.message


def test_no_notice_when_the_clone_already_has_the_new_permission(
    admin_crm: Crm, settings: Settings
) -> None:
    install_widgets(admin_crm)
    reader = next(role for role in admin_crm.list_roles() if role.name == "Widget reader")
    admin_crm.clone_role(reader.id, name="Our widget reader")

    upgrade_widgets(settings, reader_permissions=["widgets:widget.read"])
    call_command("sync_plugins")

    assert admin_crm.list_notices() == []


def test_an_upgrade_adds_a_new_preset_role(admin_crm: Crm, settings: Settings) -> None:
    install_widgets(admin_crm)

    upgrade_widgets(settings, reader_permissions=["widgets:widget.read"], extra_role="Auditor")
    call_command("sync_plugins")

    assert "Auditor" in {role.name for role in admin_crm.list_roles() if role.is_preset}


def test_an_admin_dismisses_a_notice(admin_crm: Crm, settings: Settings) -> None:
    install_widgets(admin_crm)
    reader = next(role for role in admin_crm.list_roles() if role.name == "Widget reader")
    admin_crm.clone_role(reader.id, name="Our widget reader")
    upgrade_widgets(settings, reader_permissions=["widgets:widget.read", "widgets:widget.audit"])
    call_command("sync_plugins")
    [notice] = admin_crm.list_notices()

    admin_crm.dismiss_notice(notice.id)

    assert admin_crm.list_notices() == []


def upgrade_widgets(
    settings: Settings, reader_permissions: list[str], extra_role: str = ""
) -> None:
    """Replace the widgets plugin with a newer release whose manifest changes its presets."""
    widgets = find_plugin("widgets")
    preset_roles = {**widgets.manifest.preset_roles, "Widget reader": tuple(reader_permissions)}
    if extra_role:
        preset_roles[extra_role] = ("widgets:widget.read",)
    permissions = {**widgets.manifest.permissions, "widgets:widget.audit": "Audit widgets"}
    manifest = replace(widgets.manifest, permissions=permissions, preset_roles=preset_roles)
    settings.PATRON_PLUGINS = (replace(widgets, manifest=manifest),)


def test_a_preset_name_clash_stops_the_install_and_changes_nothing(admin_crm: Crm) -> None:
    admin_crm.create_role("Widget reader", [])

    with pytest.raises(ValidationError, match="name"):
        install_widgets(admin_crm)

    assert admin_crm.get_plugin("widgets").state == "not installed"
    assert "Widget editor" not in {role.name for role in admin_crm.list_roles()}


def test_a_failed_sync_is_logged_and_changes_nothing(
    admin_crm: Crm, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    install_widgets(admin_crm)
    admin_crm.create_role("Auditor", [])

    upgrade_widgets(settings, reader_permissions=["widgets:widget.read"], extra_role="Auditor")
    call_command("sync_plugins")

    assert "Could not update the preset Roles of widgets" in caplog.text
    assert not admin_crm.get_role(
        next(role.id for role in admin_crm.list_roles() if role.name == "Auditor")
    ).is_preset


def test_a_newly_installed_third_party_feature_plugin_starts_at_the_next_restart(
    admin_crm: Crm, settings: Settings
) -> None:
    manifest = parse_manifest('name = "gizmos"\nkind = "feature"\ncontract_versions = [1]')
    add_plugin(settings, DiscoveredPlugin("gizmos", "gizmos", manifest, ""))

    assert admin_crm.get_plugin("gizmos").restart_needed is False
    admin_crm.install_plugin("gizmos", accept_full_access=True)

    assert admin_crm.get_plugin("gizmos").restart_needed is True
    assert admin_crm.get_plugin("widgets").restart_needed is False
