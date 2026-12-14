"""Import targets: the kinds of record a CSV import can bring in, a Plugin contract extension.

The core offers Contacts. A plugin registers its own target once, when Django loads it,
usually in `AppConfig.ready()`:

    register_import_target("donations", ImportTarget(...))

A target lists the fields a column can map to, and imports one row through the `Crm` it is
given. A row's import goes through `Crm` or a Command, so it is checked and audited like any
other write, and it resolves the row's Contact through `find_or_suggest`. A row whose values
are refused raises `ValidationError`, which the import reports as a failed row.

Every import needs `core:contact.import` as well as the target's own Permission, because every
row can create a Contact.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from patron.core.contact_layout import offered_items
from patron.core.contact_matching import MatchResult
from patron.core.models import Contact
from patron.core.permissions import CONTACT_IMPORT, CORE_PLUGIN
from patron.core.plugin_registry import granting_prefixes
from patron.core.record_lookup import NotFoundError

if TYPE_CHECKING:
    from patron.core.crm import Crm


@dataclass(frozen=True)
class ImportTarget:
    """One kind of record an import can bring in.

    Attributes:
        permission: The Permission an actor needs to import this target.
        fields: The fields the actor may import, each with the label the pages show, in order.
        required_fields: The fields some column must map to before the import can start.
        import_row: Imports one row's non-blank values, keyed by field name.
    """

    name: str
    label: str
    permission: str
    fields: Callable[[Crm], dict[str, str]]
    required_fields: tuple[str, ...]
    import_row: Callable[[Crm, Mapping[str, str]], ImportedRecord]


@dataclass(frozen=True)
class ImportedRecord:
    """What one row imported: its Contact, and the record a plugin target created for it.

    `summary` describes that record in the import report, such as "$250.00 by check on Mar 2,
    2026". The Contacts target creates no other record, so it leaves `summary` blank.
    """

    match: MatchResult
    summary: str = ""


# Each import target by its name, with the plugin that registered it.
_import_targets: dict[str, tuple[str, ImportTarget]] = {}


def register_import_target(plugin: str, target: ImportTarget) -> None:
    """Offer the target while the plugin is installed and enabled."""
    _import_targets[target.name] = (plugin, target)


def offered_targets() -> list[ImportTarget]:
    """Return the targets of the core and of each enabled plugin, the core's first."""
    prefixes = granting_prefixes()
    return [target for plugin, target in _import_targets.values() if plugin in prefixes]


def import_permissions(target: ImportTarget) -> tuple[str, ...]:
    """Return the Permissions an import of the target needs. Every row can create a Contact."""
    return (CONTACT_IMPORT, target.permission)


def permitted_targets(held: Collection[str]) -> list[ImportTarget]:
    """Return the offered targets whose import Permissions are all in `held`."""
    return [
        target
        for target in offered_targets()
        if all(permission in held for permission in import_permissions(target))
    ]


def offered_target(name: str) -> ImportTarget:
    """Return the offered target with this name, or raise `NotFoundError`."""
    target = next((target for target in offered_targets() if target.name == name), None)
    if target is None:
        raise NotFoundError(name)
    return target


def _contact_fields(crm: Crm) -> dict[str, str]:
    labels = {name: item.label for name, item in offered_items().items()}
    return {name: labels[name] for name in crm.writable_contact_fields()}


def _import_contact(crm: Crm, values: Mapping[str, str]) -> ImportedRecord:
    """Find or create the row's Contact. A row that names no kind is a person."""
    return ImportedRecord(crm.find_or_suggest({"kind": Contact.Kind.PERSON, **values}))


# A plugin target finds each row's Contact through this target's fields and `import_row`.
CONTACTS_TARGET = ImportTarget(
    name="contacts",
    label="Contacts",
    permission=CONTACT_IMPORT,
    fields=_contact_fields,
    required_fields=("name",),
    import_row=_import_contact,
)
register_import_target(CORE_PLUGIN, CONTACTS_TARGET)
