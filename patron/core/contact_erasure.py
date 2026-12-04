"""Erasing a Contact: remove the personal details the organization may let go of.

`Crm.erase_contact` checks the Permission, locks the Contact, and opens the transaction.
This module does the erasing inside that transaction: the core's records first, then each
plugin's, through the erase handler the plugin registered in `plugin_handlers`.

The core keeps the Contact's kind, name, and mailing address, because a campaign finance
report names each Donor with a full name and address. It erases everything else it holds,
from the Contact and from the earlier audit trail, and leaves a `ContactErasure` record.
"""

from __future__ import annotations

from collections.abc import Iterable

from django.db import connection

from patron.core import contact_merge
from patron.core.models import Contact, ContactErasure, Note, Relationship, Tag
from patron.core.plugin_handlers import ERASE, PluginHandlerError, run_handlers

# Each Contact column an erasure clears, with the empty value it leaves.
ERASED_COLUMNS: dict[str, object] = {
    "preferred_name": "",
    "form_of_address": "",
    "email": "",
    "phone": "",
    "preferred_contact_method": "",
    "custom_values": {},
}

# The audit columns that hold erased content, by table. Migration 0020 allows an erasure to
# blank these values in the earlier audit rows, and nothing else.
REDACTED_AUDIT_COLUMNS = {
    Contact._meta.db_table: list(ERASED_COLUMNS),
    Note._meta.db_table: ["text"],
    Tag._meta.db_table: ["name"],
    Relationship._meta.db_table: ["kind", "contact_id", "related_contact_id"],
}

AUDIT_REDACTION_SETTING = "patron.audit_redaction"


class EraseFailedError(Exception):
    """A plugin could not erase its records, so the erasure changed nothing."""


def erase_records(contact_id: int) -> None:
    """Erase the Contact's notes, tags, Relationships, and personal details.

    The Contact becomes do-not-contact, so no list reaches a person who asked to be forgotten.
    Raises `EraseFailedError` when a plugin's handler fails. The caller's transaction must
    then roll back, which undoes every step.
    """
    contact = Contact.objects.get(pk=contact_id)
    erasure = ContactErasure(
        contact=contact,
        erased_fields=[name for name in ERASED_COLUMNS if getattr(contact, name)],
        notes_erased=Note.objects.filter(contact_id=contact_id).delete()[0],
        tags_erased=Tag.objects.filter(contact_id=contact_id).delete()[0],
        relationships_erased=_delete_relationships(contact_id),
    )
    Contact.objects.filter(pk=contact_id).update(**ERASED_COLUMNS, do_not_contact=True)
    erasure.plugins = _run_plugin_handlers(contact_id)
    erasure.save()
    _redact_audit_history([contact_id, *contact_merge.absorbed_contact_ids(contact_id)])


def _delete_relationships(contact_id: int) -> int:
    deleted, _ = Relationship.objects.filter(Relationship.involving(contact_id)).delete()
    return deleted


def _run_plugin_handlers(contact_id: int) -> list[str]:
    try:
        return run_handlers(ERASE, contact_id)
    except PluginHandlerError as error:
        raise EraseFailedError(
            f"Erase failed: {error.plugin} could not erase its records."
        ) from error


def _redact_audit_history(contact_ids: list[int]) -> None:
    """Blank the erased content in every audit row of these Contacts, the erasure's own included.

    Each row keeps its actor, time, event type, and the names of the columns it changed, so
    the trail still shows who did what and when.
    """
    _set_audit_redaction("on")
    for table, columns in REDACTED_AUDIT_COLUMNS.items():
        _redact_audit_rows(table, columns, contact_ids)
    _set_audit_redaction("")


def _redact_audit_rows(table: str, columns: Iterable[str], contact_ids: list[int]) -> None:
    """Blank the named columns' values in the table's audit rows that involve the Contacts.

    A Relationship row involves a Contact on either side, and its audit row carries only the
    `contact` side's id, so the related side is matched in the row's recorded changes.
    """
    columns = list(columns)
    related_ids = [str(contact_id) for contact_id in contact_ids]
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE audit_entries
            SET changes = (
                SELECT jsonb_object_agg(
                    column_name,
                    CASE WHEN column_name = ANY(%s) THEN '{"old": null, "new": null}'::jsonb
                    ELSE change END
                )
                FROM jsonb_each(changes) AS changed(column_name, change)
            )
            WHERE table_name = %s
                AND changes ?| %s
                AND (
                    contact_id = ANY(%s)
                    OR changes #>> '{related_contact_id,old}' = ANY(%s)
                    OR changes #>> '{related_contact_id,new}' = ANY(%s)
                )
            """,
            [columns, table, columns, contact_ids, related_ids, related_ids],
        )


def _set_audit_redaction(value: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [AUDIT_REDACTION_SETTING, value])
