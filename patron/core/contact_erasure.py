"""Erasing a Contact: remove the personal details the organization may let go of.

`Crm.erase_contact` checks the Permission, locks the Contact, and opens the transaction.
This module does the erasing inside that transaction: the core's records first, then each
plugin's, through the erase handler the plugin registered in `plugin_handlers`.

The core keeps the Contact's kind, name, and mailing address, because a campaign finance
report names each Donor with a full name and address. It erases everything else it holds,
from the Contact and from the earlier audit trail, and leaves a `ContactErasure` record.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db import connection

from patron.core import contact_merge
from patron.core.models import Contact, ContactErasure, Note, Relationship, Tag
from patron.core.plugin_handlers import PluginHandlerError, run_erase_handlers

# Each Contact column an erasure clears, with the empty value it leaves.
ERASED_COLUMNS: dict[str, object] = {
    "preferred_name": "",
    "form_of_address": "",
    "email": "",
    "phone": "",
    "preferred_contact_method": "",
    "custom_values": {},
}


@dataclass(frozen=True)
class AuditRedaction:
    """Which audit rows of one table an erasure redacts, and which of their columns.

    A row is redacted when its Contact id is an erased Contact's, or when one of
    `other_contact_columns` held that id before or after the change. Each of `columns` then
    keeps its name and loses its values.
    """

    columns: list[str]
    other_contact_columns: tuple[str, ...] = ()


# Each core table's audit rows that may hold erased content. Migration 0020 lets an erasure
# blank values in audit rows and do nothing else; this list says which values it blanks.
AUDIT_REDACTIONS = {
    Contact._meta.db_table: AuditRedaction(list(ERASED_COLUMNS)),
    Note._meta.db_table: AuditRedaction(["text"]),
    Tag._meta.db_table: AuditRedaction(["name"]),
    # A Relationship's audit row carries only its `contact` side's id.
    Relationship._meta.db_table: AuditRedaction(
        ["kind", "contact_id", "related_contact_id"], ("related_contact_id",)
    ),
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
        relationships_erased=Relationship.objects.filter(
            Relationship.involving(contact_id)
        ).delete()[0],
    )
    Contact.objects.filter(pk=contact_id).update(**ERASED_COLUMNS, do_not_contact=True)
    erasure.plugins = _run_plugin_handlers(contact_id)
    erasure.save()
    _redact_audit_history([contact_id, *contact_merge.absorbed_contact_ids(contact_id)])


def _run_plugin_handlers(contact_id: int) -> list[str]:
    try:
        return run_erase_handlers(contact_id)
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
    for table, redaction in AUDIT_REDACTIONS.items():
        _redact_audit_rows(table, redaction, contact_ids)
    _set_audit_redaction("")


def _redact_audit_rows(table: str, redaction: AuditRedaction, contact_ids: list[int]) -> None:
    involves_contact = ["contact_id = ANY(%(contact_ids)s)"]
    for column in redaction.other_contact_columns:
        # Column names come from AUDIT_REDACTIONS, never from input.
        involves_contact += [
            f"changes #>> '{{{column},old}}' = ANY(%(id_texts)s)",
            f"changes #>> '{{{column},new}}' = ANY(%(id_texts)s)",
        ]
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            UPDATE audit_entries
            SET changes = (
                SELECT jsonb_object_agg(
                    column_name,
                    CASE WHEN column_name = ANY(%(columns)s)
                    THEN '{{"old": null, "new": null}}'::jsonb
                    ELSE change END
                )
                FROM jsonb_each(changes) AS changed(column_name, change)
            )
            WHERE table_name = %(table)s
                AND changes ?| %(columns)s
                AND ({" OR ".join(involves_contact)})
            """,
            {
                "columns": redaction.columns,
                "table": table,
                "contact_ids": contact_ids,
                "id_texts": [str(contact_id) for contact_id in contact_ids],
            },
        )


def _set_audit_redaction(value: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [AUDIT_REDACTION_SETTING, value])
