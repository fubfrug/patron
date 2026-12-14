"""Plugin panels: blocks of the Contact page that plugins offer, a Plugin contract extension.

A plugin registers each panel once, when Django loads it, usually in `AppConfig.ready()`:

    register_panel("donations", Panel("donations:donations", "Donations", ...))

A panel's name starts with its plugin's name and a colon, as a Key figure's does, so it never
takes the name of a field or a core panel. A panel names the Permission its reader needs. Its
`read` returns what its template draws, as the `panel` variable, for the Contact as the reader
sees it. A panel shows only where an Admin places it in a Contact page layout.

While its plugin is disabled, a panel leaves the page but stays placeable, so it keeps its
place when an Admin saves the layout and comes back when the plugin is enabled again.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from patron.core.contact_record import ContactRecord
from patron.core.plugin_registry import granting_prefixes, installed_manifests

if TYPE_CHECKING:
    from patron.core.crm import Crm


@dataclass(frozen=True)
class Panel:
    """One panel a plugin offers.

    Attributes:
        name: How the layout names it: its plugin's name, a colon, then its own name.
        label: What the Admin's layout page calls it, such as "Donations".
        template: The template that draws it. It reads its values from `panel`.
        permission: The Permission a reader needs to see it.
        read: Returns the template's `panel` values for one Contact as the `Crm`'s actor
            sees it.
    """

    name: str
    label: str
    template: str
    permission: str
    read: Callable[[Crm, ContactRecord], Mapping[str, object]]


# Each panel by its name, with the plugin that registered it.
_panels: dict[str, tuple[str, Panel]] = {}


def register_panel(plugin: str, panel: Panel) -> None:
    """Offer the panel while the plugin is installed and enabled.

    Raises:
        ValueError: the panel's name does not start with the plugin's name and a colon.
    """
    if not panel.name.startswith(f"{plugin}:"):
        raise ValueError(f"Name the panel {plugin}:<name>, not {panel.name}.")
    _panels[panel.name] = (plugin, panel)


def offered_panels() -> list[Panel]:
    """Return the panels of each enabled plugin."""
    return _panels_of(granting_prefixes())


def placeable_panel_names() -> frozenset[str]:
    """Return the names of the panels of each installed plugin, enabled or not."""
    installed = {manifest.name for manifest in installed_manifests()}
    return frozenset(panel.name for panel in _panels_of(installed))


def _panels_of(plugins: Collection[str]) -> list[Panel]:
    return [panel for plugin, panel in _panels.values() if plugin in plugins]
