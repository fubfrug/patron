"""The core's Permissions, named `plugin:resource.action` (ADR 0005), and their denial error."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied, ValidationError

CONTACT_READ = "core:contact.read"
CONTACT_WRITE = "core:contact.write"
CONTACT_READ_SENSITIVE = "core:contact.read_sensitive"
ACCESS_MANAGE = "core:access.manage"

# Every Permission a Role may contain, with the plain description the Admin pages show.
PERMISSIONS = {
    CONTACT_READ: "Read Contacts and their history",
    CONTACT_WRITE: "Create and change Contacts",
    CONTACT_READ_SENSITIVE: "Read and write Sensitive fields and notes",
    ACCESS_MANAGE: "Manage Roles, Groups, and Group membership",
}


class PermissionDeniedError(PermissionDenied):
    """The actor lacks the Permission an operation needs.

    It subclasses Django's `PermissionDenied`, so a page that lets it escape answers 403.
    """

    def __init__(self, permission: str) -> None:
        super().__init__(f"Permission denied: this needs the Permission {permission}.")


def refuse_unknown_permissions(names: list[str]) -> None:
    """Validate a Role's Permissions: each one must be in `PERMISSIONS`."""
    unknown = sorted(set(names) - set(PERMISSIONS))
    if unknown:
        raise ValidationError(f"Unknown Permissions: {', '.join(unknown)}.")
