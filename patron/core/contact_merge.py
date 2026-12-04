"""Merging two Contacts: move every record of the absorbed Contact to the kept Contact.

`Crm.merge_contacts` checks the Permission, locks both Contacts, and opens the transaction.
This module does the moving inside that transaction: the core's records first, then each
plugin's, through the merge handler the plugin registered.

A plugin registers its handler once, when Django loads it, usually in `AppConfig.ready()`:

    register_merge_handler("donations", move_donations)

A handler takes the kept and the absorbed Contact ids. It moves its plugin's records and does
no outside I/O, because the merge may still roll back after it returns.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from django.db.models import Case, Exists, F, OuterRef, ProtectedError, When
from django.db.models.functions import Lower

from patron.core.contact_matching import move_suggested_matches
from patron.core.models import Contact, ContactMerge, Note, Relationship, Tag
from patron.core.plugin_registry import installed_manifests_in_requires_order

logger = logging.getLogger(__name__)

type MergeHandler = Callable[[int, int], None]

# Each plugin's merge handler, by plugin name.
_merge_handlers: dict[str, MergeHandler] = {}


class MergeFailedError(Exception):
    """A plugin's records could not follow the merge, so the merge changed nothing."""


def register_merge_handler(plugin: str, handler: MergeHandler) -> None:
    """Run `handler(kept_id, absorbed_id)` in every merge while the plugin is installed."""
    _merge_handlers[plugin] = handler


def move_records(kept_id: int, absorbed_id: int) -> None:
    """Move the absorbed Contact's records to the kept Contact, then delete it.

    Raises `MergeFailedError` when a plugin's records could not follow. The caller's
    transaction must then roll back, which undoes every move.
    """
    _keep_do_not_contact(kept_id, absorbed_id)
    Note.objects.filter(contact_id=absorbed_id).update(contact_id=kept_id)
    _move_tags(kept_id, absorbed_id)
    _move_relationships(kept_id, absorbed_id)
    move_suggested_matches(kept_id, absorbed_id)
    _run_plugin_handlers(kept_id, absorbed_id)
    _leave_tombstone(kept_id, absorbed_id)


def _run_plugin_handlers(kept_id: int, absorbed_id: int) -> None:
    """Run the handler of each installed plugin, a plugin after every plugin it requires.

    A disabled plugin's handler runs too: its records stay, so they must follow the Contact.
    """
    for manifest in installed_manifests_in_requires_order():
        handler = _merge_handlers.get(manifest.name)
        if handler is None:
            continue
        # A handler is plugin code and may fail in any way. Each failure means the same thing:
        # the merge stops and changes nothing.
        try:
            handler(kept_id, absorbed_id)
        except Exception as error:
            logger.exception(f"The {manifest.name} merge handler failed")
            raise MergeFailedError(
                f"Merge failed: {manifest.name} could not move its records."
            ) from error


def _leave_tombstone(kept_id: int, absorbed_id: int) -> None:
    """Delete the absorbed Contact and make its id, and every id it had absorbed, lead here.

    A record that still points to the absorbed Contact through a `PROTECT` foreign key means
    a plugin's handler missed it. The merge then fails instead of losing the record.
    """
    ContactMerge.objects.filter(kept_contact_id=absorbed_id).update(kept_contact_id=kept_id)
    try:
        Contact.objects.filter(pk=absorbed_id).delete()
    except ProtectedError as error:
        tables = sorted({record._meta.db_table for record in error.protected_objects})
        logger.warning(f"Merge stopped: no handler moved the rows in {tables}")
        raise MergeFailedError(
            f"Merge failed: records in {', '.join(tables)} still belong to the duplicate."
        ) from error
    ContactMerge.objects.create(absorbed_contact_id=absorbed_id, kept_contact_id=kept_id)


def kept_contact_id(absorbed_id: int) -> int | None:
    """Return the id of the Contact that absorbed this id in a merge, or None if none did."""
    tombstones = ContactMerge.objects.filter(absorbed_contact_id=absorbed_id)
    return tombstones.values_list("kept_contact_id", flat=True).first()


def absorbed_contact_ids(kept_id: int) -> list[int]:
    """Return the ids of every Contact the kept Contact absorbed, directly or in turn."""
    tombstones = ContactMerge.objects.filter(kept_contact_id=kept_id)
    return list(tombstones.values_list("absorbed_contact_id", flat=True))


def _keep_do_not_contact(kept_id: int, absorbed_id: int) -> None:
    """Mark the kept Contact do-not-contact if the absorbed Contact was, so no opt-out is lost.

    The kept Contact's other fields stay as they are.
    """
    if Contact.objects.filter(pk=absorbed_id, do_not_contact=True).exists():
        Contact.objects.filter(pk=kept_id).update(do_not_contact=True)


def _move_tags(kept_id: int, absorbed_id: int) -> None:
    """Move the tags the kept Contact lacks, matching names in any letter case. Drop the rest."""
    kept_names = Tag.objects.filter(contact_id=kept_id).values(name_key=Lower("name"))
    absorbed_tags = Tag.objects.filter(contact_id=absorbed_id)
    absorbed_tags.annotate(name_key=Lower("name")).filter(name_key__in=kept_names).delete()
    absorbed_tags.update(contact_id=kept_id)


def _move_relationships(kept_id: int, absorbed_id: int) -> None:
    """Move each Relationship of the absorbed Contact to the kept Contact.

    A Relationship between the two Contacts would link the kept Contact to itself, and one
    the kept Contact already has with the same Contact and kind would be a copy. Both are
    dropped, so the moved rows keep the Relationship constraints.
    """
    absorbed = Relationship.objects.filter(Relationship.involving(absorbed_id))
    absorbed.filter(Relationship.involving(kept_id)).delete()
    other_side = Case(
        When(contact_id=absorbed_id, then=F("related_contact_id")), default=F("contact_id")
    )
    kept_copy = Relationship.objects.filter(
        Relationship.involving(kept_id),
        Relationship.involving(OuterRef("other_id")),
        kind=OuterRef("kind"),
    )
    absorbed.annotate(other_id=other_side).filter(Exists(kept_copy)).delete()
    absorbed.filter(contact_id=absorbed_id).update(contact_id=kept_id)
    absorbed.filter(related_contact_id=absorbed_id).update(related_contact_id=kept_id)
