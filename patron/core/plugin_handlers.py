"""The handlers plugins register to run inside a merge or an erasure of Contacts.

A plugin registers each handler once, when Django loads it, usually in `AppConfig.ready()`:

    register_merge_handler("donations", move_donations)
    register_erase_handler("donations", erase_donor_details)

A merge handler takes the kept and the absorbed Contact ids. An erase handler takes the
erased Contact's id. A handler runs inside the operation's transaction and does no outside
I/O, because the operation may still roll back after it returns.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from patron.core.plugin_registry import installed_manifests_in_requires_order

logger = logging.getLogger(__name__)

MERGE = "merge"
ERASE = "erase"

type MergeHandler = Callable[[int, int], None]
type EraseHandler = Callable[[int], None]

# Each operation's handlers, by plugin name.
_handlers: dict[str, dict[str, Callable[..., None]]] = {MERGE: {}, ERASE: {}}


class PluginHandlerError(Exception):
    """A plugin's handler failed, so the operation it ran in must roll back."""

    def __init__(self, plugin: str) -> None:
        super().__init__(plugin)
        self.plugin = plugin


def register_merge_handler(plugin: str, handler: MergeHandler) -> None:
    """Run `handler(kept_id, absorbed_id)` in every merge while the plugin is installed."""
    _handlers[MERGE][plugin] = handler


def register_erase_handler(plugin: str, handler: EraseHandler) -> None:
    """Run `handler(contact_id)` in every erasure while the plugin is installed."""
    _handlers[ERASE][plugin] = handler


def run_handlers(operation: str, *contact_ids: int) -> list[str]:
    """Run each installed plugin's handler for the operation, a plugin after those it requires.

    A disabled plugin's handler runs too: its records stay, so they must follow the Contact.
    Returns the names of the plugins whose handler ran. Raises `PluginHandlerError` when one
    fails; the caller's transaction must then roll back.
    """
    ran = []
    for manifest in installed_manifests_in_requires_order():
        handler = _handlers[operation].get(manifest.name)
        if handler is None:
            continue
        # A handler is plugin code and may fail in any way. Each failure means the same thing:
        # the operation stops and changes nothing.
        try:
            handler(*contact_ids)
        except Exception as error:
            logger.exception(f"The {manifest.name} {operation} handler failed")
            raise PluginHandlerError(manifest.name) from error
        ran.append(manifest.name)
    return ran
