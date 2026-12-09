"""The Admin's Contact setup operations of `Crm`: custom fields, Sensitive fields, and layouts.

They live here so `crm.py` stays readable. `Crm` mixes them in and supplies `require` and the
audit actor, so they pass through the same pipeline as every other core operation.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from django.core.exceptions import ValidationError

from patron.core.audit_actor import audited_transaction
from patron.core.contact_fields import contact_field_names
from patron.core.contact_layout import (
    SectionSpec,
    check_key_figure_row,
    layout_sections,
    offered_items,
    section_spec,
)
from patron.core.contact_record import hidden_field_names
from patron.core.key_figures import placeable_key_figure_names
from patron.core.models import Contact, CustomField, KeyFigureRow, LayoutSection, SensitiveField
from patron.core.permissions import ACCESS_MANAGE, CONTACT_READ


@dataclass(frozen=True)
class FieldSetting:
    """One Contact field as the Admin's fields page lists it."""

    name: str
    label: str
    is_sensitive: bool


class ContactSetupOperations:
    """Operations that shape every Contact: which fields exist, which are Sensitive, and where
    each field, panel, and Key figure sits on the Contact page."""

    # `Crm` supplies these two.
    _audit_actor: str
    require: Callable[[str], None]

    def set_field_sensitive(self, field_name: str, *, sensitive: bool) -> None:
        """Mark one Contact field Sensitive, or Standard again, and leave the others as they are."""
        self.require(ACCESS_MANAGE)
        _refuse_non_contact_fields([field_name])
        with audited_transaction(self._audit_actor):
            if sensitive:
                SensitiveField.objects.get_or_create(field_name=field_name)
            else:
                SensitiveField.objects.filter(field_name=field_name).delete()

    def add_custom_field(self, name: str, label: str) -> CustomField:
        """Add a text field that staff can fill in on every Contact, such as "precinct"."""
        self.require(ACCESS_MANAGE)
        # A Contact column's name is taken too, even one staff never set, such as the
        # `custom_values` column itself: the history names columns and fields alike.
        taken = {
            *offered_items(),
            *placeable_key_figure_names(),
            *(column.name for column in Contact._meta.get_fields()),
        }
        if name in taken:
            raise ValidationError({"name": f"Another field or panel is already named {name}."})
        custom_field = CustomField(name=name, label=label)
        custom_field.full_clean()
        with audited_transaction(self._audit_actor):
            custom_field.save()
        return custom_field

    def field_settings(self) -> list[FieldSetting]:
        """Return every Contact field, core then custom, with whether it is Sensitive."""
        self.require(ACCESS_MANAGE)
        sensitive = hidden_field_names(can_read_sensitive=False)
        return [
            FieldSetting(item.name, item.label, item.name in sensitive)
            for item in offered_items().values()
            if item.is_field
        ]

    def set_sensitive_fields(self, field_names: Collection[str]) -> frozenset[str]:
        """Make exactly these Contact fields Sensitive, and every other field Standard."""
        self.require(ACCESS_MANAGE)
        _refuse_non_contact_fields(field_names)
        with audited_transaction(self._audit_actor):
            SensitiveField.objects.exclude(field_name__in=field_names).delete()
            for field_name in field_names:
                SensitiveField.objects.get_or_create(field_name=field_name)
        return frozenset(field_names)

    def contact_layout(self, kind: str) -> tuple[SectionSpec, ...]:
        """Return the Contact page layout for one Contact kind, sections in order."""
        self.require(CONTACT_READ)
        sections = LayoutSection.objects.filter(contact_kind=kind).order_by("position")
        return tuple(section_spec(section) for section in sections)

    def contact_key_figures(self, kind: str) -> tuple[str, ...]:
        """Return the names in the Key figures row for one Contact kind, in order."""
        self.require(CONTACT_READ)
        row = KeyFigureRow.objects.filter(contact_kind=kind).first()
        return tuple(row.item_names) if row else ()

    def set_contact_layout(
        self,
        kind: str,
        sections: Sequence[SectionSpec],
        *,
        key_figures: Sequence[str] | None = None,
    ) -> tuple[SectionSpec, ...]:
        """Replace the Contact page layout for one Contact kind.

        `key_figures` replaces the Key figures row too, in order. None leaves the row as it is.
        """
        self.require(ACCESS_MANAGE)
        rows = layout_sections(kind, sections)
        if key_figures is not None:
            check_key_figure_row(key_figures)
        with audited_transaction(self._audit_actor):
            LayoutSection.objects.filter(contact_kind=kind).delete()
            LayoutSection.objects.bulk_create(rows)
            if key_figures is not None:
                KeyFigureRow.objects.update_or_create(
                    contact_kind=kind, defaults={"item_names": list(key_figures)}
                )
        return tuple(section_spec(row) for row in rows)


def _refuse_non_contact_fields(field_names: Collection[str]) -> None:
    unknown = sorted(set(field_names) - set(contact_field_names()))
    if unknown:
        raise ValidationError(f"These are not Contact fields: {', '.join(unknown)}.")
