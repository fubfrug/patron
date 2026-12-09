"""The handlers plugins register to run inside a merge or an erasure of Contacts.

A plugin registers each handler once, when Django loads it, usually in `AppConfig.ready()`:

    register_merge_handler("donations", move_donations)
    register_erase_handler(
        "donations", erase_donor_details, audit_columns={"donation_perks": ["note"]}
    )

A merge handler takes the kept and the absorbed Contact ids. An erase handler takes the
erased Contact's id. `audit_columns` names, by audited table, the columns whose values the
handler erases, so the erasure also blanks them in the table's earlier audit rows.

A handler runs inside the operation's transaction and does no outside I/O, because the
operation may still roll back after it returns.

Every installed Feature plugin must register both handlers, because each one handles its own
records (ADR 0003). A plugin with nothing to move or erase registers a handler that does
nothing. A merge or an erasure refuses to run without every installed plugin's handler, so a
person's details can't stay behind in a plugin that was skipped.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from graphlib import CycleError

from patron.core.plugin_manifest import FEATURE_KIND, PluginManifest
from patron.core.plugin_registry import (
    installed_manifests_in_requires_order,
    unavailable_installed_plugins,
)

logger = logging.getLogger(__name__)

type MergeHandler = Callable[[int, int], None]
type EraseHandler = Callable[[int], None]

# Each plugin's handlers, by plugin name.
_merge_handlers: dict[str, MergeHandler] = {}
_erase_handlers: dict[str, EraseHandler] = {}
_erased_audit_columns: dict[str, dict[str, list[str]]] = {}


class PluginHandlerError(Exception):
    """A plugin's handler failed, so the operation it ran in must roll back."""

    def __init__(self, plugin: str) -> None:
        super().__init__(plugin)
        self.plugin = plugin


def register_merge_handler(plugin: str, handler: MergeHandler) -> None:
    """Run `handler(kept_id, absorbed_id)` in every merge while the plugin is installed."""
    _merge_handlers[plugin] = handler


def register_erase_handler(
    plugin: str,
    handler: EraseHandler,
    *,
    audit_columns: Mapping[str, Sequence[str]] | None = None,
) -> None:
    """Run `handler(contact_id)` in every erasure while the plugin is installed.

    Each audited table in `audit_columns` must record the Contact id in its audit rows.
    """
    _erase_handlers[plugin] = handler
    _erased_audit_columns[plugin] = {
        table: list(columns) for table, columns in (audit_columns or {}).items()
    }


def erased_audit_columns(plugin: str) -> dict[str, list[str]]:
    """Return the columns, by audited table, whose values the plugin's erase handler erases."""
    return _erased_audit_columns.get(plugin, {})


def run_merge_handlers(kept_id: int, absorbed_id: int) -> None:
    _run_in_requires_order(_merge_handlers, "merge", lambda handler: handler(kept_id, absorbed_id))


def run_erase_handlers(contact_id: int) -> list[str]:
    """Run every erase handler. Return the names of the plugins whose handler ran."""
    return _run_in_requires_order(_erase_handlers, "erase", lambda handler: handler(contact_id))


def _run_in_requires_order[Handler](
    handlers: Mapping[str, Handler], operation: str, call: Callable[[Handler], None]
) -> list[str]:
    """Call each installed plugin's handler, a plugin after every plugin it requires.

    A disabled plugin's handler runs too: its records stay, so they must follow the Contact.
    Returns the names of the plugins whose handler ran. Raises `PluginHandlerError` when one
    fails; the caller's transaction must then roll back.
    """
    ran = []
    for manifest in _plugins_in_requires_order(operation):
        handler = handlers.get(manifest.name)
        if handler is None and manifest.kind != FEATURE_KIND:
            continue
        if handler is None:
            logger.error(f"The {operation} stopped: {manifest.name} has no {operation} handler")
            raise PluginHandlerError(manifest.name)
        # A handler is plugin code and may fail in any way. Each failure means the same thing:
        # the operation stops and changes nothing.
        try:
            call(handler)
        except Exception as error:
            logger.exception(f"The {manifest.name} {operation} handler failed")
            raise PluginHandlerError(manifest.name) from error
        ran.append(manifest.name)
    return ran


def _plugins_in_requires_order(operation: str) -> list[PluginManifest]:
    """Return every installed plugin's manifest in requires order.

    Raises `PluginHandlerError` when an installed plugin can't run, or plugins require each
    other, since the operation would then skip some plugin's records.
    """
    unavailable = unavailable_installed_plugins()
    if unavailable:
        logger.error(f"The {operation} stopped: the installed plugin {unavailable[0]} can't run")
        raise PluginHandlerError(unavailable[0])
    try:
        return installed_manifests_in_requires_order()
    except CycleError as error:
        cycle = error.args[1]
        logger.error(f"The {operation} stopped: these plugins require each other: {cycle}")
        raise PluginHandlerError(cycle[0]) from error
