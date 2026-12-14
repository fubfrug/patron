"""Pipeline step 7: hide Sensitive data, giving one Contact as its reader may see it.

A reader without `core:contact.read_sensitive` gets no Sensitive field and no Sensitive note.
They are left out, not blanked, so nothing hints at what is hidden.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from django.contrib.auth.models import User

from patron.core.contact_fields import CORE_CONTACT_FIELDS, field_value
from patron.core.models import (
    AuditEntry,
    Contact,
    ContactErasure,
    ContactMerge,
    Note,
    Relationship,
    SensitiveField,
    Tag,
)
from patron.core.permissions import CONTACT_READ_SENSITIVE
from patron.core.plugin_audit import audited_plugin_tables

# Tables whose audit rows hold no Sensitive data, so every reader of the Contact sees them whole.
# A tag's name, a Relationship's kind and Contact ids, and a merge's two Contact ids are
# always Standard.
STANDARD_TABLES = frozenset(
    {Tag._meta.db_table, Relationship._meta.db_table, ContactMerge._meta.db_table}
)


@dataclass(frozen=True)
class NoteRecord:
    """One note as its reader sees it. It holds no link back to the unfiltered Contact."""

    id: int
    author: User
    written_at: datetime
    text: str
    is_sensitive: bool

    @classmethod
    def from_note(cls, note: Note) -> NoteRecord:
        return cls(note.id, note.author, note.written_at, note.text, note.is_sensitive)


@dataclass(frozen=True)
class ContactRecord:
    """One Contact's visible fields, and its visible notes, newest first."""

    id: int
    fields: Mapping[str, object]
    notes: tuple[NoteRecord, ...]

    @property
    def heading(self) -> str:
        """The Contact's name, or its id when the reader may not see the name."""
        return str(self.fields.get("name") or f"Contact {self.id}")

    @property
    def display(self) -> dict[str, object]:
        """Each field as the pages show it: a choice field gives its label, not its stored value."""
        return {name: _label(name, value) for name, value in self.fields.items()}


def hidden_field_names(*, can_read_sensitive: bool) -> frozenset[str]:
    """Return the Contact fields a reader may neither see nor write."""
    if can_read_sensitive:
        return frozenset()
    return frozenset(SensitiveField.objects.values_list("field_name", flat=True))


def contact_record(
    contact: Contact, field_names: Iterable[str], *, can_read_sensitive: bool
) -> ContactRecord:
    """Return the named fields and the notes of a Contact that the reader may see."""
    hidden = hidden_field_names(can_read_sensitive=can_read_sensitive)
    notes = Note.objects.filter(contact=contact).select_related("author")
    if not can_read_sensitive:
        notes = notes.filter(is_sensitive=False)
    return ContactRecord(
        id=contact.id,
        fields=_visible_fields(contact, field_names, hidden),
        notes=tuple(NoteRecord.from_note(note) for note in notes.order_by("-written_at", "-id")),
    )


def contact_summary(
    contact: Contact, field_names: Iterable[str], hidden: frozenset[str]
) -> ContactRecord:
    """Return a Contact's visible fields without its notes, for a list such as search results.

    `hidden` comes from `hidden_field_names`, found once for the whole list.
    """
    return ContactRecord(
        id=contact.id, fields=_visible_fields(contact, field_names, hidden), notes=()
    )


def _visible_fields(
    contact: Contact, field_names: Iterable[str], hidden: frozenset[str]
) -> dict[str, object]:
    return {name: field_value(contact, name) for name in field_names if name not in hidden}


def visible_history(entries: list[AuditEntry], permissions: Collection[str]) -> list[AuditEntry]:
    """Return a Contact's audit entries with what the reader may not see left out.

    An entry from a plugin's audited table shows only to a reader who holds the Permission
    the plugin names for that table. It then stays whole: Sensitive is a mark on Contact fields
    and notes, so a plugin's own records hold no Sensitive data.

    For a reader without Sensitive access, an entry for a Sensitive note is left out. A Contact
    entry loses its Sensitive fields, and an update that changed only Sensitive fields is left
    out, so no empty entry hints at it. An erasure entry loses the names of Sensitive fields
    and its count of Sensitive notes, so it never says whether the Contact had any. An entry
    from a table in `STANDARD_TABLES` stays whole. An entry from any other table is left out,
    until that table says how to hide its Sensitive data: an unknown table fails closed
    instead of leaking.
    """
    plugin_tables = audited_plugin_tables()
    entries = [entry for entry in entries if _may_read_table(entry, plugin_tables, permissions)]
    if CONTACT_READ_SENSITIVE in permissions:
        return entries
    hidden_fields = hidden_field_names(can_read_sensitive=False)
    sensitive_notes = _sensitive_note_ids(entries)
    standard_tables = STANDARD_TABLES | plugin_tables.keys()
    return [
        entry for entry in entries if _shown(entry, hidden_fields, sensitive_notes, standard_tables)
    ]


def _may_read_table(
    entry: AuditEntry, plugin_tables: Mapping[str, str], permissions: Collection[str]
) -> bool:
    """Say whether the reader holds the Permission for the entry's table, if a plugin names one."""
    permission = plugin_tables.get(entry.table_name)
    return permission is None or permission in permissions


def _shown(
    entry: AuditEntry,
    hidden_fields: frozenset[str],
    sensitive_notes: set[int],
    standard_tables: Collection[str],
) -> bool:
    """Say whether a reader without Sensitive access sees the entry. Drop its hidden fields."""
    if entry.table_name in standard_tables:
        return True
    if entry.table_name == Note._meta.db_table:
        return entry.row_id not in sensitive_notes
    if entry.table_name == Contact._meta.db_table:
        return _hide_fields(entry, hidden_fields)
    if entry.table_name == ContactErasure._meta.db_table:
        _hide_erased_fields(entry, hidden_fields)
        return True
    return False


def _hide_fields(entry: AuditEntry, hidden_fields: frozenset[str]) -> bool:
    """Drop the hidden fields from a Contact entry. Say whether anything is left to show.

    An entry that changed only hidden fields has nothing left, so no empty entry hints at it.
    """
    shown = _visible_changes(entry.changes, hidden_fields)
    if entry.changes and not shown:
        return False
    entry.changes = shown
    return True


def _hide_erased_fields(entry: AuditEntry, hidden_fields: frozenset[str]) -> None:
    """Drop what an erasure entry says about hidden fields and Sensitive notes.

    Only the entry that created the erasure has these keys. A merge's later update does not.
    """
    entry.changes.pop("sensitive_notes_erased", None)
    erased_fields = entry.changes.get("erased_fields")
    if erased_fields is None:
        return
    shown = [name for name in erased_fields["new"] if name not in hidden_fields]
    entry.changes["erased_fields"] = {**erased_fields, "new": shown}


def _visible_changes(
    changes: Mapping[str, Mapping[str, object]], hidden_fields: frozenset[str]
) -> dict[str, Mapping[str, object]]:
    """Return a Contact entry's column changes without its hidden fields.

    Custom values share one column, so their change loses each hidden custom field's key.
    If what is left did not change, the column is left out too. None and {} both mean empty.
    """
    shown = {name: change for name, change in changes.items() if name not in hidden_fields}
    if "custom_values" not in shown:
        return shown
    custom_change = {
        side: _without(values, hidden_fields) for side, values in shown["custom_values"].items()
    }
    if (custom_change["old"] or {}) == (custom_change["new"] or {}):
        del shown["custom_values"]
    else:
        shown["custom_values"] = custom_change
    return shown


def _without(values: object, hidden_fields: frozenset[str]) -> object:
    """Return a side of a custom values change without its hidden keys. None stays None."""
    if not isinstance(values, dict):
        return values
    return {name: value for name, value in values.items() if name not in hidden_fields}


def _sensitive_note_ids(entries: list[AuditEntry]) -> set[int]:
    """Return the ids of the notes in these entries that are, or ever were, Sensitive.

    The audit diffs cover a note created as Sensitive. The current rows cover a note whose
    creation is in another Contact's history, such as a note a merge moved here.
    """
    note_ids = {entry.row_id for entry in entries if entry.table_name == Note._meta.db_table}
    ever_sensitive = {entry.row_id for entry in entries if _was_ever_sensitive(entry)}
    now_sensitive = Note.objects.filter(pk__in=note_ids, is_sensitive=True).values_list(
        "pk", flat=True
    )
    return (ever_sensitive & note_ids) | set(now_sensitive)


def _was_ever_sensitive(entry: AuditEntry) -> bool:
    """Say whether the entry's row was Sensitive before or after the change it records."""
    change = entry.changes.get("is_sensitive", {})
    return change.get("old") is True or change.get("new") is True


def _label(field_name: str, value: object) -> object:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if field_name not in CORE_CONTACT_FIELDS:
        return value
    choices = dict(Contact._meta.get_field(field_name).flatchoices)
    return choices.get(value, value)
