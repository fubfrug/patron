"""The core's Permissions, named `plugin:resource.action` (ADR 0005), and their denial error."""

from __future__ import annotations

from collections.abc import Collection

from django.core.exceptions import PermissionDenied, ValidationError

CONTACT_READ = "core:contact.read"
CONTACT_WRITE = "core:contact.write"
ACCESS_MANAGE = "core:access.manage"
PLUGIN_MANAGE = "core:plugin.manage"

# Every Permission a Role may contain, with the plain description the Admin pages show.
PERMISSIONS = {
    CONTACT_READ: "Read Contacts and their history",
    CONTACT_WRITE: "Create and change Contacts",
    ACCESS_MANAGE: "Manage Roles, Groups, and Group membership",
    PLUGIN_MANAGE: "Install, disable, and remove plugins, and export their data",
}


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

    The catalogue defaults to the core's Permissions. `Crm` passes the full catalogue, which
    adds the Permissions of installed plugins. Migration 0004 names this function, so it stays.
    """
    unknown = sorted(set(names) - set(catalogue))
    if unknown:
        raise ValidationError(f"Unknown Permissions: {', '.join(unknown)}.")
