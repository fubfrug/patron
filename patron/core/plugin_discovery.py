"""Plugin discovery: find each plugin by entry point and refuse one that cannot start.

Settings call `discover_plugins()` once, at startup. Discovery reads each `plugin.toml`
without importing any package, so no plugin code runs. A refusal goes to the error log and to
the Plugins page.

Settings then load a Feature plugin as a Django app only when Patron ships it, or when an
Admin installed it and so accepted the full-access warning. A newly installed third-party
Feature plugin starts at the next restart.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from importlib.machinery import PathFinder
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from typing import Protocol

from patron.core.plugin_manifest import (
    FEATURE_KIND,
    MANIFEST_FILE,
    InvalidManifestError,
    PluginManifest,
    load_manifest,
)

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "patron.plugins"

# The Plugin contract version this core implements. The core also runs plugins built for the
# version before it, so a contract change gives plugin authors one release to catch up.
PLUGIN_CONTRACT_VERSION = 1

# Plugins whose package sits inside this one ship with Patron itself.
FIRST_PARTY_PACKAGE = "patron"

# The plugins Patron ships. Patron is not an installed Python package, so it has no entry
# points of its own: discovery checks these as if it did.
SHIPPED_PLUGINS = (EntryPoint(name="donations", value="patron.donations", group=ENTRY_POINT_GROUP),)


@dataclass(frozen=True)
class DiscoveredPlugin:
    """One plugin the core found. `refusal` is empty when the plugin may start."""

    name: str
    module: str
    manifest: PluginManifest | None
    refusal: str

    @property
    def first_party(self) -> bool:
        """Whether Patron ships this plugin. Every other plugin is third-party."""
        return self.module == FIRST_PARTY_PACKAGE or self.module.startswith(
            f"{FIRST_PARTY_PACKAGE}."
        )

    @property
    def accepted(self) -> bool:
        return self.manifest is not None and not self.refusal

    @property
    def is_feature(self) -> bool:
        """Whether discovery accepted the plugin and it is a Feature plugin, which runs code."""
        return self.accepted and self.manifest.kind == FEATURE_KIND

    @property
    def needs_full_access_warning(self) -> bool:
        """A third-party Feature plugin runs in-process, so it can read and change all data."""
        return self.is_feature and not self.first_party


def discover_plugins(
    plugin_entry_points: Iterable[EntryPoint] | None = None,
    contract_version: int = PLUGIN_CONTRACT_VERSION,
) -> tuple[DiscoveredPlugin, ...]:
    """Check every plugin entry point, in order, and log each refusal.

    Args:
        plugin_entry_points: the entry points to check. By default, the plugins Patron ships,
            then every installed one in the `patron.plugins` group. Each one's value names the
            plugin's package.
        contract_version: the Plugin contract version of the running core.
    """
    if plugin_entry_points is None:
        plugin_entry_points = [*SHIPPED_PLUGINS, *entry_points(group=ENTRY_POINT_GROUP)]
    plugins: list[DiscoveredPlugin] = []
    taken: set[str] = set()
    for entry_point in plugin_entry_points:
        plugin = _check(entry_point, contract_version, taken)
        if plugin.refusal:
            logger.error(f"The plugin {plugin.name} will not start. {plugin.refusal}")
        else:
            taken.add(plugin.name)
        plugins.append(plugin)
    return tuple(plugins)


def feature_plugin_apps(
    plugins: Iterable[DiscoveredPlugin], installed_names: Collection[str]
) -> list[str]:
    """Return the Django apps to load: each accepted Feature plugin that may run code.

    A third-party Feature plugin runs only once an Admin has installed it. A disabled plugin
    stays loaded, so enabling it again needs no restart; removing it unloads it at restart.
    """
    return [
        plugin.module
        for plugin in plugins
        if plugin.is_feature and (plugin.first_party or plugin.name in installed_names)
    ]


class Cursor(Protocol):
    """The part of a DB-API cursor that `installed_plugin_names` uses."""

    def execute(self, query: str) -> object: ...

    def fetchall(self) -> list[tuple[object, ...]]: ...


def installed_plugin_names(cursor: Cursor) -> frozenset[str]:
    """Read which plugins an Admin installed, before Django's database layer is ready.

    Before the first migration there is no table yet, and so no installed plugin.
    """
    cursor.execute("SELECT to_regclass('installed_plugins') IS NOT NULL")
    [(table_exists,)] = cursor.fetchall()
    if not table_exists:
        return frozenset()
    cursor.execute("SELECT name FROM installed_plugins")
    return frozenset(str(name) for (name,) in cursor.fetchall())


def contract_refusal(
    manifest: PluginManifest, contract_version: int = PLUGIN_CONTRACT_VERSION
) -> str:
    """Explain why the core can't run a plugin built for these contract versions, or return ""."""
    if not {contract_version - 1, contract_version} & set(manifest.contract_versions):
        versions = ", ".join(str(version) for version in manifest.contract_versions)
        return (
            f"It supports Plugin contract versions {versions}, but this Patron runs version"
            f" {contract_version} and also accepts version {contract_version - 1}."
        )
    return ""


def _check(entry_point: EntryPoint, contract_version: int, taken: set[str]) -> DiscoveredPlugin:
    name, module = entry_point.name, entry_point.value
    try:
        manifest = load_manifest(_manifest_path(module))
    except (InvalidManifestError, FileNotFoundError) as error:
        return DiscoveredPlugin(name, module, None, str(error))
    refusal = _refusal(name, manifest, contract_version, taken)
    return DiscoveredPlugin(name, module, manifest, refusal)


def _manifest_path(module: str) -> Path:
    """Find the package's `plugin.toml` without running its code or its parents' code.

    `importlib.util.find_spec` would import each parent package, so this walks the import
    path one package at a time instead.
    """
    search_path = None
    for part in module.split("."):
        spec = PathFinder.find_spec(part, search_path)
        if spec is None or not spec.submodule_search_locations:
            raise FileNotFoundError(f"Patron cannot find the package {module}.")
        search_path = list(spec.submodule_search_locations)
    path = Path(search_path[0]) / MANIFEST_FILE
    if not path.is_file():
        raise FileNotFoundError(f"The package {module} has no {MANIFEST_FILE}.")
    return path


def _refusal(name: str, manifest: PluginManifest, contract_version: int, taken: set[str]) -> str:
    """Explain why a plugin with a valid manifest still cannot start, or return ""."""
    if manifest.name != name:
        return (
            f"Its entry point is named {name}, but its {MANIFEST_FILE}"
            f" names itself {manifest.name}."
        )
    if name in taken:
        return f"Another plugin already uses the name {name}."
    return contract_refusal(manifest, contract_version)
