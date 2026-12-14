"""The Contact page layout: the items an Admin may place, and a Contact arranged by layout.

An item is a field, a panel, or a Key figure. The catalog of offered items is the one place
that knows where items come from: core fields, custom fields, core panels, the panels of
enabled plugins, and the Key figures of the core and of enabled plugins. Like every item,
they appear only where an Admin places them.

Fields and panels go in the layout's sections. Key figures and fields go in the Key figures
row above the tabs.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.utils.text import capfirst

from patron.core.contact_fields import CORE_CONTACT_FIELDS, custom_field_labels
from patron.core.contact_record import ContactRecord
from patron.core.key_figures import (
    MAX_KEY_FIGURES,
    KeyFigure,
    offered_key_figures,
    placeable_key_figure_names,
)
from patron.core.models import Contact, LayoutSection
from patron.core.plugin_panels import Panel, offered_panels, placeable_panel_names

if TYPE_CHECKING:
    from patron.core.crm import Crm

# One section of a layout: its title, and the names of its items in order.
type SectionSpec = tuple[str, tuple[str, ...]]

# Core fields whose value the Contact page shows as a link, with the link's scheme.
LINKED_FIELDS = {"email": "mailto:", "phone": "tel:"}


@dataclass(frozen=True)
class OfferedItem:
    """A field, panel, or Key figure an Admin may place.

    A panel names the template that draws it, and a plugin's panel also carries what reads
    its values. A field with a link scheme shows its value as a link, such as `tel:` for a phone.
    A Key figure carries what reads its value.
    """

    name: str
    label: str
    panel_template: str = ""
    link_scheme: str = ""
    key_figure: KeyFigure | None = None
    plugin_panel: Panel | None = None

    @property
    def is_panel(self) -> bool:
        return bool(self.panel_template)

    @property
    def is_field(self) -> bool:
        return not self.is_panel and self.key_figure is None


CORE_PANELS = (
    OfferedItem("notes", "Notes", "core/notes_panel.html"),
    OfferedItem("tags", "Tags", "core/tags_panel.html"),
    OfferedItem("relationships", "Relationships", "core/relationships_panel.html"),
)


def offered_items() -> dict[str, OfferedItem]:
    """Return every item an Admin may place, by name. Names are unique across all sources."""
    core_fields = [
        OfferedItem(
            name,
            capfirst(Contact._meta.get_field(name).verbose_name),
            link_scheme=LINKED_FIELDS.get(name, ""),
        )
        for name in CORE_CONTACT_FIELDS
    ]
    custom_fields = [OfferedItem(name, label) for name, label in custom_field_labels().items()]
    key_figures = [
        OfferedItem(figure.name, figure.label, key_figure=figure)
        for figure in offered_key_figures()
    ]
    plugin_panels = [
        OfferedItem(panel.name, panel.label, panel.template, plugin_panel=panel)
        for panel in offered_panels()
    ]
    items = [*core_fields, *custom_fields, *CORE_PANELS, *plugin_panels, *key_figures]
    return {item.name: item for item in items}


def section_spec(section: LayoutSection) -> SectionSpec:
    return (section.title, tuple(section.item_names))


def layout_sections(kind: str, sections: Sequence[SectionSpec]) -> list[LayoutSection]:
    """Check a whole layout for one Contact kind, and return its unsaved rows.

    Raises:
        ValidationError: the kind is unknown, an item is not offered or is a Key figure, an
            item is placed twice, or a section title is blank or too long.
    """
    if kind not in Contact.Kind.values:
        raise ValidationError(f"{kind} is not a kind of Contact.")
    placed = [name for _, item_names in sections for name in item_names]
    figures = sorted(set(placed) & placeable_key_figure_names())
    if figures:
        raise ValidationError(f"Place Key figures in the Key figures row: {', '.join(figures)}.")
    # A disabled plugin's panel may stay in its section, so it comes back in place.
    _refuse_unknown(placed, {*offered_items(), *placeable_panel_names()})
    _refuse_placed_twice(placed)
    rows = [
        LayoutSection(contact_kind=kind, position=position, title=title, item_names=list(names))
        for position, (title, names) in enumerate(sections)
    ]
    for row in rows:
        _check_section(row)
    return rows


def check_key_figure_row(item_names: Sequence[str]) -> None:
    """Check the names an Admin placed in the Key figures row: Key figures and fields.

    A Key figure of a disabled plugin may stay in the row, so it comes back in place.

    Raises:
        ValidationError: more than five names, a panel, a name nothing offers, or a name
            placed twice.
    """
    if len(item_names) > MAX_KEY_FIGURES:
        raise ValidationError(
            f"Place at most {MAX_KEY_FIGURES} Key figures. You placed {len(item_names)}."
        )
    offered = offered_items()
    panels = sorted(name for name in item_names if name in offered and offered[name].is_panel)
    if panels:
        names = ", ".join(panels)
        raise ValidationError(f"Place panels in a section, not the Key figures row: {names}.")
    _refuse_unknown(item_names, {*offered, *placeable_key_figure_names()})
    _refuse_placed_twice(item_names)


def _refuse_unknown(placed: Sequence[str], placeable: Collection[str]) -> None:
    unknown = sorted(set(placed) - set(placeable))
    if unknown:
        raise ValidationError(f"Nothing offers these items: {', '.join(unknown)}.")


def _refuse_placed_twice(placed: Sequence[str]) -> None:
    twice = sorted({name for name in placed if placed.count(name) > 1})
    if twice:
        raise ValidationError(f"Place each item once. Placed more than once: {', '.join(twice)}.")


def _check_section(row: LayoutSection) -> None:
    """Check one section's own fields, and name the section in any error."""
    try:
        # The old layout's rows still hold these positions until the new rows replace them.
        row.full_clean(validate_constraints=False)
    except ValidationError as error:
        title = row.title or "(no title)"
        raise ValidationError(f"Section {title}: {' '.join(error.messages)}") from error


@dataclass(frozen=True)
class ShownItem:
    """One item of the Contact page as its reader sees it: a field's value, a panel, or a
    Key figure's value and note."""

    label: str
    value: object = ""
    link: str = ""
    panel_template: str = ""
    note: str = ""
    # What a plugin's panel template draws, as its `panel` variable.
    panel_values: Mapping[str, object] | None = None


@dataclass(frozen=True)
class ShownSection:
    title: str
    items: tuple[ShownItem, ...]


def arrange(
    crm: Crm, record: ContactRecord, layout: Sequence[SectionSpec]
) -> tuple[ShownSection, ...]:
    """Arrange a Contact's visible fields and panels in the layout's order.

    A field the reader may not see is not in the record, so it is left out, as is a field
    with no value. A plugin's panel shows only to a reader who holds its Permission. A
    section left with nothing to show is left out too, so no empty heading hints at what is
    hidden. An item nothing offers any more, such as a disabled plugin's panel, is skipped.
    """
    offered = offered_items()
    permissions = crm.permissions()
    shown = []
    for title, item_names in layout:
        items = [
            _shown_section_item(crm, record, offered[name], permissions)
            for name in item_names
            if name in offered
        ]
        visible = tuple(item for item in items if item is not None)
        if visible:
            shown.append(ShownSection(title, visible))
    return tuple(shown)


def _shown_section_item(
    crm: Crm, record: ContactRecord, item: OfferedItem, permissions: frozenset[str]
) -> ShownItem | None:
    panel = item.plugin_panel
    if panel is None:
        return _shown_item(record, item)
    values = _permitted_read(panel, crm, record, permissions)
    if values is None:
        return None
    return ShownItem(item.label, panel_template=item.panel_template, panel_values=values)


def _permitted_read(
    offering: Panel | KeyFigure,
    crm: Crm,
    record: ContactRecord,
    permissions: frozenset[str],
) -> object | None:
    """Read a plugin offering for the Contact, or return None when the reader may not see it."""
    if offering.permission not in permissions:
        return None
    return offering.read(crm, record)


def _shown_item(record: ContactRecord, item: OfferedItem) -> ShownItem | None:
    if item.is_panel:
        return ShownItem(item.label, panel_template=item.panel_template)
    if record.fields.get(item.name) in (None, "", False):
        return None
    value = record.display[item.name]
    link = f"{item.link_scheme}{value}" if item.link_scheme else ""
    return ShownItem(item.label, value, link)


def key_figure_row(
    crm: Crm, record: ContactRecord, item_names: Sequence[str]
) -> tuple[ShownItem, ...]:
    """Return the Key figures row as its reader sees it, in the Admin's order.

    A field shows as in a section. A Key figure shows when the reader holds its Permission and
    it has a value. Anything else is left out and the row closes up, as is a name nothing
    offers any more, such as a disabled plugin's Key figure.
    """
    offered = offered_items()
    permissions = crm.permissions()
    shown = []
    for name in item_names:
        item = offered.get(name)
        if item is None or item.is_panel:
            continue
        figure = _shown_figure(crm, record, item, permissions)
        if figure is not None:
            shown.append(figure)
    return tuple(shown)


def _shown_figure(
    crm: Crm, record: ContactRecord, item: OfferedItem, permissions: frozenset[str]
) -> ShownItem | None:
    key_figure = item.key_figure
    if key_figure is None:
        return _shown_item(record, item)
    figure = _permitted_read(key_figure, crm, record, permissions)
    if figure is None:
        return None
    return ShownItem(item.label, figure.value, note=figure.note)
