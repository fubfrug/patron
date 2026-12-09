"""The core's Permissions, named `plugin:resource.action` (ADR 0005), and their denial error."""

from __future__ import annotations

import re
from collections.abc import Collection

from django.core.exceptions import PermissionDenied, ValidationError

# Permission names follow `plugin:resource.action` (ADR 0005). A plugin name follows NAME_PART.
NAME_PART = r"[a-z][a-z0-9_]*"
PERMISSION_NAME = re.compile(rf"(?P<plugin>{NAME_PART}):{NAME_PART}\.{NAME_PART}")

# The plugin part of every core Permission. No plugin may take this name.
CORE_PLUGIN = "core"

CONTACT_READ = "core:contact.read"
CONTACT_WRITE = "core:contact.write"
CONTACT_READ_SENSITIVE = "core:contact.read_sensitive"
CONTACT_IMPORT = "core:contact.import"
CONTACT_ERASE = "core:contact.erase"
ACCESS_MANAGE = "core:access.manage"
PLUGIN_MANAGE = "core:plugin.manage"

# Every Permission a Role may contain, with the plain description the Admin pages show.
PERMISSIONS = {
    CONTACT_READ: "Read Contacts and their history",
    CONTACT_WRITE: "Create and change Contacts",
    CONTACT_READ_SENSITIVE: "Read and write Sensitive fields and notes",
    CONTACT_IMPORT: "Import Contacts and other records from a CSV file",
    CONTACT_ERASE: "Erase a Contact's personal details on request",
    ACCESS_MANAGE: "Manage Roles, Groups, and Group membership",
    PLUGIN_MANAGE: "Install, disable, and remove plugins, and export their data",
}


def permission_prefix(permission: str) -> str:
    """The plugin part of a `plugin:resource.action` Permission name."""
    return permission.partition(":")[0]


class PermissionDeniedError(PermissionDenied):
    """The actor lacks the Permission an operation needs.

    It subclasses Django's `PermissionDenied`, so a page that lets it escape answers 403.
    """

    def __init__(self, permission: str) -> None:
        super().__init__(f"Permission denied: this needs the Permission {permission}.")


def refuse_unknown_permissions(
    names: Collection[str], catalogue: Collection[str] = PERMISSIONS
) -> None:
    """Validate a Role's Permissions: each one must be in the catalogue.

    The catalogue defaults to the core's Permissions. `Role.clean()` passes the full catalogue,
    which adds the Permissions of installed plugins. Migration 0004 names this function.
    """
    unknown = sorted(set(names) - set(catalogue))
    if unknown:
        raise ValidationError(f"Unknown Permissions: {', '.join(unknown)}.")
