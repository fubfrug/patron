"""The registry behind each kind of item plugins offer to the Contact page, such as Key figures
and panels (ADR 0008).

Every offered item follows the same rules, whatever its kind:

- Its name starts with its plugin's name and a colon, as a Permission's does, so it never takes
  the name of a field or of another plugin's item.
- It is offered while its plugin is installed and enabled.
- It stays placeable while its plugin is disabled, so it keeps its place when an Admin saves
  the layout, and comes back in place when the plugin is enabled again.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from patron.core.permissions import CORE_PLUGIN
from patron.core.plugin_registry import granting_prefixes, installed_manifests


class Offering(Protocol):
    """Anything a plugin offers by name."""

    @property
    def name(self) -> str: ...


class PluginOfferings[Item: Offering]:
    """The items of one kind that the core and plugins offer, by name."""

    def __init__(self, kind: str) -> None:
        self._kind = kind
        # Each item by its name, with the plugin that registered it.
        self._items: dict[str, tuple[str, Item]] = {}

    def register(self, plugin: str, item: Item) -> None:
        """Offer the item while the plugin is installed and enabled.

        Raises:
            ValueError: the item's name does not start with the plugin's name and a colon.
        """
        if not item.name.startswith(f"{plugin}:"):
            raise ValueError(f"Name the {self._kind} {plugin}:<name>, not {item.name}.")
        self._items[item.name] = (plugin, item)

    def offered(self) -> list[Item]:
        """Return the items of the core and of each enabled plugin."""
        return self._items_of(granting_prefixes())

    def placeable_names(self) -> frozenset[str]:
        """Return the names of the items of the core and of each installed plugin."""
        installed = {CORE_PLUGIN, *(manifest.name for manifest in installed_manifests())}
        return frozenset(item.name for item in self._items_of(installed))

    def _items_of(self, plugins: Collection[str]) -> list[Item]:
        return [item for plugin, item in self._items.values() if plugin in plugins]
