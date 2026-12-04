"""Plugin discovery: find each plugin by entry point and refuse one that cannot start.

Settings call `discover_plugins()` once, at startup, and add each accepted Feature plugin to
`INSTALLED_APPS`. A refused plugin never becomes a Django app, so none of its code runs. The
refusal goes to the error log and to the Plugins page.

Discovery reads each `plugin.toml` without importing the plugin's package.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from importlib.util import find_spec
from pathlib import Path

from patron.core.plugin_manifest import (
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
    def needs_full_access_warning(self) -> bool:
        """A third-party Feature plugin runs in-process, so it can read and change all data."""
        return self.accepted and self.manifest.kind == "feature" and not self.first_party


def discover_plugins(
    plugin_entry_points: Iterable[EntryPoint] | None = None,
    contract_version: int = PLUGIN_CONTRACT_VERSION,
) -> tuple[DiscoveredPlugin, ...]:
    """Check every plugin entry point, in order, and log each refusal.

    Args:
        plugin_entry_points: the entry points to check. By default, every installed one in
            the `patron.plugins` group. Each one's value names the plugin's package.
        contract_version: the Plugin contract version of the running core.
    """
    if plugin_entry_points is None:
        plugin_entry_points = entry_points(group=ENTRY_POINT_GROUP)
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


def feature_plugin_apps(plugins: Iterable[DiscoveredPlugin]) -> list[str]:
    """Return the Django app of each accepted Feature plugin, for `INSTALLED_APPS`."""
    return [
        plugin.module for plugin in plugins if plugin.accepted and plugin.manifest.kind == "feature"
    ]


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
    """Find the package's `plugin.toml` without running the package's code."""
    try:
        spec = find_spec(module)
    except ModuleNotFoundError:
        spec = None
    if spec is None or not spec.submodule_search_locations:
        raise FileNotFoundError(f"Patron cannot find the package {module}.")
    path = Path(next(iter(spec.submodule_search_locations))) / MANIFEST_FILE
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
