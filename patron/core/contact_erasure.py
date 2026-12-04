"""Erasing a Contact: remove the personal details the organization may let go of.

`Crm.erase_contact` checks the Permission, locks the Contact, and opens the transaction.
This module does the erasing inside that transaction: the core's records first, then each
plugin's, through the erase handler the plugin registered in `plugin_handlers`.

The core keeps the Contact's kind, name, and mailing address, because a campaign finance
report names each Donor with a full name and address. It erases everything else it holds.
It then leaves a `ContactErasure` record, whose insert makes the database blank the erased
values in the earlier audit rows (migration 0020).
"""

from __future__ import annotations

from patron.core.contact_fields import custom_field_labels
from patron.core.models import Contact, ContactErasure, Note, Relationship, Tag
from patron.core.plugin_handlers import (
    PluginHandlerError,
    erased_audit_columns,
    run_erase_handlers,
)

# Each Contact column an erasure clears, with the empty value it leaves.
ERASED_COLUMNS: dict[str, object] = {
    "preferred_name": "",
    "form_of_address": "",
    "email": "",
    "phone": "",
    "preferred_contact_method": "",
    "custom_values": {},
}

# The core's audited tables whose earlier audit rows hold erased content, and which columns of
# them an erasure blanks. A Relationship's audit row carries only its `contact` side's id, so
# its `related_contact_id` change also ties it to the erased Contact.
CORE_AUDIT_REDACTIONS = {
    Contact._meta.db_table: {"columns": list(ERASED_COLUMNS)},
    Note._meta.db_table: {"columns": ["text"]},
    Tag._meta.db_table: {"columns": ["name"]},
    Relationship._meta.db_table: {
        "columns": ["kind", "contact_id", "related_contact_id"],
        "contact_columns": ["related_contact_id"],
    },
}


class EraseFailedError(Exception):
    """A plugin could not erase its records, so the erasure changed nothing."""


def erase_records(contact_id: int) -> None:
    """Erase the Contact's notes, tags, Relationships, and personal details.

    The Contact becomes do-not-contact, so no list reaches a person who asked to be forgotten.
    Raises `EraseFailedError` when a plugin's handler fails. The caller's transaction must
    then roll back, which undoes every step.
    """
    contact = Contact.objects.get(pk=contact_id)
    notes = Note.objects.filter(contact_id=contact_id)
    erasure = ContactErasure(
        contact=contact,
        erased_fields=_fields_with_values(contact),
        notes_erased=notes.filter(is_sensitive=False).count(),
        sensitive_notes_erased=notes.filter(is_sensitive=True).count(),
    )
    notes.delete()
    erasure.tags_erased = Tag.objects.filter(contact_id=contact_id).delete()[0]
    erasure.relationships_erased = Relationship.objects.filter(
        Relationship.involving(contact_id)
    ).delete()[0]
    Contact.objects.filter(pk=contact_id).update(**ERASED_COLUMNS, do_not_contact=True)
    erasure.plugins = _run_plugin_handlers(contact_id)
    erasure.audit_redactions = _audit_redactions(erasure.plugins)
    erasure.save()


def _fields_with_values(contact: Contact) -> list[str]:
    """Name the erased core fields, then the custom fields, that held a value."""
    core = [name for name in ERASED_COLUMNS if name != "custom_values" and getattr(contact, name)]
    custom = [name for name in custom_field_labels() if contact.custom_values.get(name)]
    return core + custom


def _run_plugin_handlers(contact_id: int) -> list[str]:
    try:
        return run_erase_handlers(contact_id)
    except PluginHandlerError as error:
        raise EraseFailedError(
            f"Erase failed: {error.plugin} could not erase its records."
        ) from error


def _audit_redactions(plugins: list[str]) -> dict[str, dict[str, list[str]]]:
    """Return the core's audit redactions, and those of each plugin whose handler ran."""
    redactions = dict(CORE_AUDIT_REDACTIONS)
    for plugin in plugins:
        for table, columns in erased_audit_columns(plugin).items():
            redactions[table] = {"columns": columns}
    return redactions
