"""Pipeline step 7: hide Sensitive data, giving one Contact as its reader may see it.

A reader without `core:contact.read_sensitive` gets no Sensitive field and no Sensitive note.
They are left out, not blanked, so nothing hints at what is hidden.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from patron.core.models import AuditEntry, Contact, Note, SensitiveField


@dataclass(frozen=True)
class ContactRecord:
    """One Contact's visible fields, and its visible notes, newest first."""

    id: int
    fields: Mapping[str, object]
    notes: tuple[Note, ...]

    @property
    def display(self) -> dict[str, object]:
        """Each field as the pages show it: a choice field gives its label, not its stored value."""
        return {name: _label(name, value) for name, value in self.fields.items()}


def sensitive_field_names() -> frozenset[str]:
    return frozenset(SensitiveField.objects.values_list("field_name", flat=True))


def contact_record(
    contact: Contact, field_names: Iterable[str], *, can_read_sensitive: bool
) -> ContactRecord:
    """Return the named fields and the notes of a Contact that the reader may see."""
    hidden = frozenset() if can_read_sensitive else sensitive_field_names()
    notes = Note.objects.filter(contact=contact).select_related("author")
    if not can_read_sensitive:
        notes = notes.filter(is_sensitive=False)
    return ContactRecord(
        id=contact.id,
        fields={name: getattr(contact, name) for name in field_names if name not in hidden},
        notes=tuple(notes.order_by("-written_at", "-id")),
    )


def visible_history(entries: list[AuditEntry], *, can_read_sensitive: bool) -> list[AuditEntry]:
    """Return a Contact's audit entries with Sensitive data left out.

    An entry for a Sensitive note is left out. A Contact entry loses its Sensitive fields,
    and an update that changed only Sensitive fields is left out, so no empty entry hints at it.
    """
    if can_read_sensitive:
        return entries
    hidden_fields = sensitive_field_names()
    sensitive_notes = _sensitive_note_ids(entries)
    visible = []
    for entry in entries:
        if entry.table_name == Note._meta.db_table and entry.row_id in sensitive_notes:
            continue
        if entry.table_name == Contact._meta.db_table and not _hide_fields(entry, hidden_fields):
            continue
        visible.append(entry)
    return visible


def _sensitive_note_ids(entries: list[AuditEntry]) -> set[int]:
    """Return the ids of the notes in these entries that are, or ever were, Sensitive."""
    note_entries = [entry for entry in entries if entry.table_name == Note._meta.db_table]
    ever_sensitive = {
        entry.row_id
        for entry in note_entries
        if True in entry.changes.get("is_sensitive", {}).values()
    }
    note_ids = {entry.row_id for entry in note_entries}
    now_sensitive = Note.objects.filter(pk__in=note_ids, is_sensitive=True).values_list(
        "pk", flat=True
    )
    return ever_sensitive | set(now_sensitive)


def _hide_fields(entry: AuditEntry, hidden_fields: frozenset[str]) -> bool:
    """Remove hidden fields from the entry's changes. Return whether anything is left to show."""
    if not entry.changes:
        return True
    entry.changes = {
        name: change for name, change in entry.changes.items() if name not in hidden_fields
    }
    return bool(entry.changes)


def _label(field_name: str, value: object) -> object:
    choices = dict(Contact._meta.get_field(field_name).flatchoices)
    return choices.get(value, value)
