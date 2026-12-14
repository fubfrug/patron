"""Plugin panels: blocks of the Contact page that plugins offer, a Plugin contract extension.

A plugin registers each panel once, when Django loads it, usually in `AppConfig.ready()`:

    register_panel("donations", Panel("donations:donations", "Donations", ...))

A panel follows the naming and placement rules of every plugin offering, in
`plugin_offerings`. It names the Permission its reader needs. Its `read` returns what its
template draws, as the `panel` variable, for the Contact as the reader sees it. A panel shows
only where an Admin places it in a Contact page layout.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from patron.core.contact_record import ContactRecord
from patron.core.plugin_offerings import PluginOfferings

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


_panels = PluginOfferings[Panel]("panel")


def register_panel(plugin: str, panel: Panel) -> None:
    """Offer the panel while the plugin is installed and enabled.

    Raises:
        ValueError: the panel's name does not start with the plugin's name and a colon.
    """
    _panels.register(plugin, panel)


def offered_panels() -> list[Panel]:
    """Return the panels of each enabled plugin."""
    return _panels.offered()


def placeable_panel_names() -> frozenset[str]:
    """Return the names of the panels of each installed plugin, enabled or not."""
    return _panels.placeable_names()
