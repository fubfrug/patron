"""The plugin lifecycle: install, enable, disable, export, remove, and upgrade preset Roles.

`Crm` checks the Permission and opens the audited transaction, then calls these functions.
The management command `sync_plugins` calls `sync_preset_roles` at startup, as a system actor.
"""

from __future__ import annotations

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from itertools import chain

from django.apps import AppConfig, apps
from django.core import serializers
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import QuerySet

from patron.core.models import InstalledPlugin, Notice, Role
from patron.core.permissions import permission_prefix
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_manifest import PluginManifest
from patron.core.plugin_registry import accepted_plugin, discovered_plugins

NOT_INSTALLED = "not installed"
ENABLED = "enabled"
DISABLED = "disabled"

MISSING_PACKAGE = "Patron cannot find this plugin's package, so it does not run."


@dataclass(frozen=True)
class PluginStatus:
    """What the Plugins page shows about one plugin. `refusal` is empty if it may run."""

    name: str
    kind: str
    state: str
    refusal: str
    first_party: bool
    retention_notice: str
    needs_full_access_warning: bool
    # An installed Feature plugin whose code is not loaded yet, until Patron restarts.
    restart_needed: bool


def full_access_warning(name: str) -> str:
    return (
        f"Warning: {name} is a third-party Feature plugin. It runs inside Patron, so it can read"
        " and change all data, including Sensitive fields. Install it only if you trust its"
        " author."
    )


def removal_warning(status: PluginStatus) -> str:
    warning = (
        f"Warning: removing {status.name} deletes all of its data, and you cannot undo it."
        " Retention law may require you to keep some of these records. Download an export"
        " first."
    )
    if status.retention_notice:
        warning += f" The plugin's retention notice: {status.retention_notice}"
    return warning


def plugin_statuses() -> list[PluginStatus]:
    """Every discovered plugin, then any installed plugin whose package is gone."""
    rows = {row.name: row for row in InstalledPlugin.objects.all()}
    statuses = [_status(plugin, rows.get(plugin.name)) for plugin in discovered_plugins()]
    found = {status.name for status in statuses}
    missing = [_missing_status(row) for name, row in sorted(rows.items()) if name not in found]
    return statuses + missing


def install(plugin: DiscoveredPlugin, *, accept_full_access: bool) -> None:
    if InstalledPlugin.objects.filter(name=plugin.name).exists():
        raise ValidationError(f"The plugin {plugin.name} is already installed.")
    if plugin.needs_full_access_warning and not accept_full_access:
        raise ValidationError(full_access_warning(plugin.name))
    _refuse_missing_requirements(plugin.manifest)
    InstalledPlugin.objects.create(name=plugin.name)
    sync_preset_roles(plugin.manifest)


def enable(plugin: DiscoveredPlugin) -> None:
    row = _installed_row(plugin.name)
    _refuse_missing_requirements(plugin.manifest)
    row.enabled = True
    row.save()


def disable(plugin: DiscoveredPlugin) -> None:
    row = _installed_row(plugin.name)
    _refuse_if_required(plugin.name, InstalledPlugin.objects.filter(enabled=True), "Disable")
    row.enabled = False
    row.save()


def export_data(plugin: DiscoveredPlugin) -> str:
    """Return every row of the plugin's own tables as Django's JSON serialization."""
    _installed_row(plugin.name, lock=False)
    app_config = _app_config(plugin)
    if app_config is None:
        return "[]"
    return serializers.serialize(
        "json", chain.from_iterable(model._base_manager.all() for model in app_config.get_models())
    )


def remove(plugin: DiscoveredPlugin, *, accept_data_loss: bool) -> None:
    """Delete the plugin's data, its preset Roles, and its Permissions in every Role."""
    row = _installed_row(plugin.name)
    _refuse_if_required(plugin.name, InstalledPlugin.objects.all(), "Remove")
    if not accept_data_loss:
        raise ValidationError(removal_warning(_status(plugin, row)))
    _delete_plugin_tables(plugin)
    Role.objects.filter(plugin=plugin.name, is_preset=True).delete()
    _strip_permissions(plugin.name)
    row.delete()


def sync_preset_roles(manifest: PluginManifest) -> None:
    """Make the plugin's preset Roles match its manifest, and raise a notice for each clone
    that lacks a Permission its preset gained.

    A preset that a newer manifest drops stays, because Groups may still hold it.
    """
    for role_name, permissions in manifest.preset_roles.items():
        preset = Role.objects.filter(plugin=manifest.name, name=role_name, is_preset=True).first()
        if preset is None:
            _create_preset(manifest.name, role_name, permissions)
            continue
        if set(permissions) == set(preset.permissions):
            continue
        added = set(permissions) - set(preset.permissions)
        preset.permissions = list(permissions)
        preset.full_clean()
        preset.save()
        _raise_clone_notices(preset, added)


def _create_preset(plugin_name: str, role_name: str, permissions: tuple[str, ...]) -> None:
    preset = Role(name=role_name, permissions=list(permissions), is_preset=True, plugin=plugin_name)
    preset.full_clean()
    preset.save()


def _raise_clone_notices(preset: Role, added: set[str]) -> None:
    for clone in preset.clones.all():
        missing = sorted(added - set(clone.permissions))
        if not missing:
            continue
        Notice.objects.create(
            message=(
                f"An upgrade of the plugin {preset.plugin} added {', '.join(missing)} to the"
                f" preset Role {preset.name}. Your clone {clone.name} does not have it."
                " Review the clone and decide whether it needs it too."
            )
        )


def _status(plugin: DiscoveredPlugin, row: InstalledPlugin | None) -> PluginStatus:
    manifest = plugin.manifest
    return PluginStatus(
        name=plugin.name,
        kind=manifest.kind if manifest else "",
        state=_state(row),
        refusal=plugin.refusal,
        first_party=plugin.first_party,
        retention_notice=manifest.retention_notice if manifest else "",
        needs_full_access_warning=plugin.needs_full_access_warning,
        restart_needed=_restart_needed(plugin, row),
    )


def _restart_needed(plugin: DiscoveredPlugin, row: InstalledPlugin | None) -> bool:
    return plugin.is_feature and row is not None and not apps.is_installed(plugin.module)


def _missing_status(row: InstalledPlugin) -> PluginStatus:
    return PluginStatus(row.name, "", _state(row), MISSING_PACKAGE, False, "", False, False)


def _state(row: InstalledPlugin | None) -> str:
    if row is None:
        return NOT_INSTALLED
    return ENABLED if row.enabled else DISABLED


def _installed_row(name: str, *, lock: bool = True) -> InstalledPlugin:
    """Return the plugin's row, locked for a write unless `lock` is False.

    A read such as an export runs outside a transaction, where a lock is an error.
    """
    rows = InstalledPlugin.objects.select_for_update() if lock else InstalledPlugin.objects.all()
    row = rows.filter(name=name).first()
    if row is None:
        raise ValidationError(f"The plugin {name} is not installed.")
    return row


def _refuse_missing_requirements(manifest: PluginManifest) -> None:
    enabled = set(InstalledPlugin.objects.filter(enabled=True).values_list("name", flat=True))
    for required in manifest.requires:
        if required not in enabled or accepted_plugin(required) is None:
            raise ValidationError(
                f"{manifest.name} requires {required}. Install and enable {required} first."
            )


def _refuse_if_required(name: str, installed: QuerySet[InstalledPlugin], action: str) -> None:
    """Refuse when a plugin among `installed` requires the named plugin."""
    for dependent in installed.values_list("name", flat=True):
        plugin = accepted_plugin(dependent)
        if plugin is not None and name in plugin.manifest.requires:
            raise ValidationError(
                f"The plugin {dependent} requires it. {action} {dependent} first."
            )


def _app_config(plugin: DiscoveredPlugin) -> AppConfig | None:
    """The Django app of a Feature plugin. An Integration plugin has none."""
    return next((config for config in apps.get_app_configs() if config.name == plugin.module), None)


def _delete_plugin_tables(plugin: DiscoveredPlugin) -> None:
    app_config = _app_config(plugin)
    if app_config is None:
        return
    for model in _deletion_order(list(app_config.get_models())):
        model._base_manager.all().delete()


def _deletion_order(plugin_models: list[type[models.Model]]) -> list[type[models.Model]]:
    """Order a plugin's models so each comes after every model that protects a link to it.

    Only `PROTECT` and `RESTRICT` links fix the order. Django follows the other kinds itself.

    Raises:
        ValidationError: the models protect links to each other in a cycle, so no order can
            delete them.
    """
    protected_by: dict[type[models.Model], set[type[models.Model]]] = {
        model: set() for model in plugin_models
    }
    for model in plugin_models:
        for field in model._meta.concrete_fields:
            target = field.related_model
            if target in protected_by and target is not model and _is_protected(field):
                protected_by[target].add(model)
    try:
        return list(TopologicalSorter(protected_by).static_order())
    except CycleError as error:
        raise ValidationError(
            "This plugin's tables protect links to each other in a cycle, so Patron can't "
            "delete them. Ask the plugin's developer for a release that can be removed."
        ) from error


def _is_protected(field: models.Field) -> bool:
    return field.remote_field.on_delete in (models.PROTECT, models.RESTRICT)


def _strip_permissions(plugin_name: str) -> None:
    for role in Role.objects.select_for_update():
        kept = [name for name in role.permissions if permission_prefix(name) != plugin_name]
        if kept != role.permissions:
            role.permissions = kept
            role.save()
