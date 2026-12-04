"""Which plugins this Patron found, which an Admin installed, and the Permissions they add.

A plugin counts as installed only when the database has its row and discovery accepted it.
A plugin whose package went away, or that a core upgrade now refuses, grants nothing.
"""

from __future__ import annotations

from graphlib import TopologicalSorter

from django.conf import settings

from patron.core.models import InstalledPlugin
from patron.core.permissions import CORE_PLUGIN, PERMISSIONS
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_manifest import PluginManifest


def discovered_plugins() -> tuple[DiscoveredPlugin, ...]:
    """Every plugin discovery found at startup, accepted or refused."""
    return settings.PATRON_PLUGINS


def find_plugin(name: str) -> DiscoveredPlugin | None:
    """Return the discovered plugin with this name, accepted or refused."""
    return next((plugin for plugin in discovered_plugins() if plugin.name == name), None)


def accepted_plugin(name: str) -> DiscoveredPlugin | None:
    plugin = find_plugin(name)
    return plugin if plugin is not None and plugin.accepted else None


def installed_manifests(*, enabled_only: bool = False) -> list[PluginManifest]:
    """Return the manifest of each installed plugin that discovery accepted."""
    rows = InstalledPlugin.objects.all()
    if enabled_only:
        rows = rows.filter(enabled=True)
    names = set(rows.values_list("name", flat=True))
    return [
        plugin.manifest
        for plugin in discovered_plugins()
        if plugin.accepted and plugin.name in names
    ]


def installed_manifests_in_requires_order() -> list[PluginManifest]:
    """Return the installed plugins' manifests, each after every plugin it requires.

    Raises:
        graphlib.CycleError: plugins require each other. Installing can't make a cycle, but
            upgrading an installed plugin's package can change what it requires.
    """
    by_name = {manifest.name: manifest for manifest in installed_manifests()}
    requirements = {
        name: [required for required in manifest.requires if required in by_name]
        for name, manifest in by_name.items()
    }
    return [by_name[name] for name in TopologicalSorter(requirements).static_order()]


def unavailable_installed_plugins() -> list[str]:
    """Name each installed plugin that discovery did not accept: its package is gone, or the
    running core refuses it. Such a plugin's code can't run, but its records stay."""
    accepted = {plugin.name for plugin in discovered_plugins() if plugin.accepted}
    unavailable = InstalledPlugin.objects.exclude(name__in=accepted)
    return sorted(unavailable.values_list("name", flat=True))


def permission_catalogue() -> dict[str, str]:
    """Every Permission a Role may hold: the core's, and each installed plugin's.

    A disabled plugin's Permissions stay in the catalogue, so Roles keep them while it is off.
    """
    catalogue = dict(PERMISSIONS)
    for manifest in installed_manifests():
        catalogue.update(manifest.permissions)
    return catalogue


def granting_prefixes() -> frozenset[str]:
    """The Permission prefixes that grant anything: the core's and each enabled plugin's."""
    enabled = {manifest.name for manifest in installed_manifests(enabled_only=True)}
    return frozenset({CORE_PLUGIN, *enabled})
