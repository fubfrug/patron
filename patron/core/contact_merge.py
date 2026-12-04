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

from django.db.models import ProtectedError, Q, QuerySet
from django.db.models.functions import Lower

from patron.core.models import Contact, ContactMerge, Note, Relationship, Tag
from patron.core.plugin_manifest import PluginManifest
from patron.core.plugin_registry import installed_manifests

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
    Note.objects.filter(contact_id=absorbed_id).update(contact_id=kept_id)
    _move_tags(kept_id, absorbed_id)
    _move_relationships(kept_id, absorbed_id)
    _run_plugin_handlers(kept_id, absorbed_id)
    _leave_tombstone(kept_id, absorbed_id)


def _run_plugin_handlers(kept_id: int, absorbed_id: int) -> None:
    """Run the handler of each installed plugin, a plugin after every plugin it requires.

    A disabled plugin's handler runs too: its records stay, so they must follow the Contact.
    """
    for manifest in _in_requires_order(installed_manifests()):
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


def _in_requires_order(manifests: list[PluginManifest]) -> list[PluginManifest]:
    """Sort the manifests so each plugin comes after every plugin it requires.

    Installed plugins hold no cycle: a plugin installs only after every plugin it requires.
    """
    by_name = {manifest.name: manifest for manifest in manifests}
    ordered: dict[str, PluginManifest] = {}

    def place(manifest: PluginManifest) -> None:
        if manifest.name in ordered:
            return
        for required in manifest.requires:
            if required in by_name:
                place(by_name[required])
        ordered[manifest.name] = manifest

    for manifest in manifests:
        place(manifest)
    return list(ordered.values())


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
    tombstone = ContactMerge.objects.filter(absorbed_contact_id=absorbed_id).first()
    return tombstone.kept_contact_id if tombstone is not None else None


def _move_tags(kept_id: int, absorbed_id: int) -> None:
    """Move the tags the kept Contact lacks, matching names in any letter case. Drop the rest."""
    kept_names = Tag.objects.filter(contact_id=kept_id).values(name_key=Lower("name"))
    absorbed_tags = Tag.objects.filter(contact_id=absorbed_id)
    absorbed_tags.annotate(name_key=Lower("name")).filter(name_key__in=kept_names).delete()
    absorbed_tags.update(contact_id=kept_id)


def _move_relationships(kept_id: int, absorbed_id: int) -> None:
    """Move each Relationship of the absorbed Contact to the kept Contact.

    A Relationship between the two Contacts would link the kept Contact to itself, and one
    the kept Contact already has with the same Contact would be a copy. Both are dropped.
    """
    _either_side(absorbed_id).filter(_either_side_q(kept_id)).delete()
    for relationship in _either_side(absorbed_id):
        other_id = _other_side(relationship, absorbed_id)
        if _has_relationship(kept_id, relationship.kind, other_id):
            relationship.delete()
            continue
        if relationship.contact_id == absorbed_id:
            relationship.contact_id = kept_id
        else:
            relationship.related_contact_id = kept_id
        relationship.save(update_fields=["contact", "related_contact"])


def _either_side_q(contact_id: int) -> Q:
    return Q(contact_id=contact_id) | Q(related_contact_id=contact_id)


def _either_side(contact_id: int) -> QuerySet[Relationship]:
    return Relationship.objects.filter(_either_side_q(contact_id))


def _other_side(relationship: Relationship, contact_id: int) -> int:
    if relationship.contact_id == contact_id:
        return relationship.related_contact_id
    return relationship.contact_id


def _has_relationship(contact_id: int, kind: str, other_id: int) -> bool:
    return _either_side(contact_id).filter(_either_side_q(other_id), kind=kind).exists()
