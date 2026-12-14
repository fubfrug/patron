"""Key figures: values about a Contact for the row at the top of its page, a Plugin contract
extension (ADR 0008).

The core offers "Contact since" and "Last note". A plugin registers its own Key figures once,
when Django loads it, usually in `AppConfig.ready()`:

    register_key_figure("donations", KeyFigure("donations:given_this_year", "Given in 2026", ...))

A Key figure's name starts with its plugin's name and a colon, as a Permission's does. No
field can have a colon in its name, so a Key figure never takes the name of a field.

A Key figure names the Permission its reader needs. It reads its value through the `Crm` it
is given, for the Contact as that reader sees it, and returns None when it has nothing to
show. A Key figure shows only where an Admin places it in the Contact page layout.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from django.utils import timezone
from django.utils.formats import date_format

from patron.core.contact_record import ContactRecord
from patron.core.permissions import CONTACT_READ, CORE_PLUGIN
from patron.core.plugin_registry import granting_prefixes, installed_manifests

if TYPE_CHECKING:
    from patron.core.crm import Crm

# Five Key figures fit one row at laptop width. This is a layout rule, not a setting.
MAX_KEY_FIGURES = 5


@dataclass(frozen=True)
class Figure:
    """What a Key figure shows for one Contact: a value, and an optional one-line note."""

    value: str
    note: str = ""


@dataclass(frozen=True)
class KeyFigure:
    """One Key figure the core or a plugin offers.

    Attributes:
        name: How the layout names it: its plugin's name, a colon, then its own name.
        label: What the row shows above the value, such as "Contact since".
        permission: The Permission a reader needs to see it.
        read: Returns the figure for one Contact as the `Crm`'s actor sees it, or None.
    """

    name: str
    label: str
    permission: str
    read: Callable[[Crm, ContactRecord], Figure | None]


# Each Key figure by its name, with the plugin that registered it.
_key_figures: dict[str, tuple[str, KeyFigure]] = {}


def register_key_figure(plugin: str, figure: KeyFigure) -> None:
    """Offer the Key figure while the plugin is installed and enabled.

    Raises:
        ValueError: the Key figure's name does not start with the plugin's name and a colon.
    """
    if not figure.name.startswith(f"{plugin}:"):
        raise ValueError(f"Name the Key figure {plugin}:<name>, not {figure.name}.")
    _key_figures[figure.name] = (plugin, figure)


def offered_key_figures() -> list[KeyFigure]:
    """Return the Key figures of the core and of each enabled plugin."""
    return _key_figures_of(granting_prefixes())


def placeable_key_figure_names() -> frozenset[str]:
    """Return the names of the Key figures of the core and of each installed plugin.

    A disabled plugin's Key figures stay placeable, so they keep their place in the row when
    an Admin saves the layout, and come back when the plugin is enabled again.
    """
    installed = {CORE_PLUGIN, *(manifest.name for manifest in installed_manifests())}
    return frozenset(figure.name for figure in _key_figures_of(installed))


def _key_figures_of(plugins: Collection[str]) -> list[KeyFigure]:
    return [figure for plugin, figure in _key_figures.values() if plugin in plugins]


def _day(moment: datetime) -> str:
    return date_format(timezone.localdate(moment), "M j, Y")


def _contact_since(crm: Crm, record: ContactRecord) -> Figure | None:
    created_at = crm.contact_since(record.id)
    return Figure(_day(created_at)) if created_at else None


def _last_note(crm: Crm, record: ContactRecord) -> Figure | None:
    """Show the date and author of the newest note the reader may see."""
    if not record.notes:
        return None
    newest = record.notes[0]
    author = newest.author.get_full_name() or newest.author.username
    return Figure(_day(newest.written_at), note=f"By {author}")


register_key_figure(
    CORE_PLUGIN, KeyFigure("core:contact_since", "Contact since", CONTACT_READ, _contact_since)
)
register_key_figure(CORE_PLUGIN, KeyFigure("core:last_note", "Last note", CONTACT_READ, _last_note))
