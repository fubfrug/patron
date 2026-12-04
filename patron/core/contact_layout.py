"""The Contact page layout: the items an Admin may place, and a Contact arranged by layout.

An item is a field or a panel. The catalog of offered items is the one place that knows
where items come from: core fields, custom fields, and core panels today. Plugin fields and
panels join the catalog with the Plugin contract, and like every item they appear only where
an Admin places them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.utils.text import capfirst

from patron.core.contact_fields import CORE_CONTACT_FIELDS, custom_field_labels
from patron.core.contact_record import ContactRecord
from patron.core.models import Contact, LayoutSection

# One section of a layout: its title, and the names of its items in order.
type SectionSpec = tuple[str, tuple[str, ...]]

# Core fields whose value the Contact page shows as a link, with the link's scheme.
LINKED_FIELDS = {"email": "mailto:", "phone": "tel:"}


@dataclass(frozen=True)
class OfferedItem:
    """A field or panel an Admin may place. A panel names the template that draws it.

    A field with a link scheme shows its value as a link, such as `tel:` for a phone.
    """

    name: str
    label: str
    panel_template: str = ""
    link_scheme: str = ""

    @property
    def is_panel(self) -> bool:
        return bool(self.panel_template)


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
    return {item.name: item for item in [*core_fields, *custom_fields, *CORE_PANELS]}


def section_spec(section: LayoutSection) -> SectionSpec:
    return (section.title, tuple(section.item_names))


def layout_sections(kind: str, sections: Sequence[SectionSpec]) -> list[LayoutSection]:
    """Check a whole layout for one Contact kind, and return its unsaved rows.

    Raises:
        ValidationError: the kind is unknown, an item is not offered, an item is placed
            twice, or a section title is blank or too long.
    """
    if kind not in Contact.Kind.values:
        raise ValidationError(f"{kind} is not a kind of Contact.")
    placed = [name for _, item_names in sections for name in item_names]
    unknown = sorted(set(placed) - set(offered_items()))
    if unknown:
        raise ValidationError(f"Nothing offers these items: {', '.join(unknown)}.")
    twice = sorted({name for name in placed if placed.count(name) > 1})
    if twice:
        raise ValidationError(f"Place each item once. Placed more than once: {', '.join(twice)}.")
    rows = [
        LayoutSection(contact_kind=kind, position=position, title=title, item_names=list(names))
        for position, (title, names) in enumerate(sections)
    ]
    for row in rows:
        _check_section(row)
    return rows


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
    """One item of the Contact page as its reader sees it: a field's value, or a panel."""

    label: str
    value: object = ""
    link: str = ""
    panel_template: str = ""


@dataclass(frozen=True)
class ShownSection:
    title: str
    items: tuple[ShownItem, ...]


def arrange(record: ContactRecord, layout: Sequence[SectionSpec]) -> tuple[ShownSection, ...]:
    """Arrange a Contact's visible fields and panels in the layout's order.

    A field the reader may not see is not in the record, so it is left out, as is a field
    with no value. A section left with nothing to show is left out too, so no empty heading
    hints at what is hidden. An item nothing offers any more is skipped.
    """
    offered = offered_items()
    shown = []
    for title, item_names in layout:
        items = [_shown_item(record, offered[name]) for name in item_names if name in offered]
        visible = tuple(item for item in items if item is not None)
        if visible:
            shown.append(ShownSection(title, visible))
    return tuple(shown)


def _shown_item(record: ContactRecord, item: OfferedItem) -> ShownItem | None:
    if item.is_panel:
        return ShownItem(item.label, panel_template=item.panel_template)
    if record.fields.get(item.name) in (None, "", False):
        return None
    value = record.display[item.name]
    link = f"{item.link_scheme}{value}" if item.link_scheme else ""
    return ShownItem(item.label, value, link)
