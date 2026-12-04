"""`Crm`: the core's typed interface, obtained for one actor (ADR 0006).

Every core operation goes through a `Crm`. Each one first checks that the actor holds its
Permission. A write then validates its input and runs inside a transaction that names the
actor, so the audit triggers can record who made the change.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import Http404

from patron.core import plugin_lifecycle
from patron.core.audit_actor import audited_transaction
from patron.core.models import AuditEntry, Contact, Group, Notice, Role
from patron.core.permissions import (
    ACCESS_MANAGE,
    CONTACT_READ,
    CONTACT_WRITE,
    PLUGIN_MANAGE,
    PermissionDeniedError,
    refuse_unknown_permissions,
)
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_lifecycle import PluginStatus
from patron.core.plugin_registry import (
    accepted_plugin,
    granting_prefixes,
    permission_catalogue,
    permission_prefix,
)

# The Contact fields staff may set, in the order the pages show them. A new column stays
# out of reach of staff until it is added here.
EDITABLE_CONTACT_FIELDS = (
    "kind",
    "name",
    "preferred_name",
    "form_of_address",
    "email",
    "phone",
    "street_address",
    "city",
    "state",
    "postal_code",
    "preferred_contact_method",
    "do_not_contact",
)


class NotFoundError(Http404):
    """No record of the requested kind has the requested id.

    It subclasses Django's `Http404`, so a page that lets it escape answers 404.
    """


class ContactNotFoundError(NotFoundError):
    """No Contact has the requested id."""


class Crm:
    """Core operations, each performed as one actor."""

    def __init__(self, actor: User) -> None:
        self._actor = actor
        self._audit_actor = f"user:{actor.pk}"

    def permissions(self) -> frozenset[str]:
        """Return every Permission the actor holds through the Roles of their Groups.

        A Permission of a plugin that is not installed and enabled grants nothing.
        """
        role_permissions = Role.objects.filter(groups__members=self._actor).values_list(
            "permissions", flat=True
        )
        prefixes = granting_prefixes()
        return frozenset(
            name
            for names in role_permissions
            for name in names
            if permission_prefix(name) in prefixes
        )

    def require(self, permission: str) -> None:
        """Raise `PermissionDeniedError` unless the actor holds the Permission (pipeline step 1)."""
        if permission not in self.permissions():
            raise PermissionDeniedError(permission)

    def create_contact(self, fields: Mapping[str, object]) -> Contact:
        self.require(CONTACT_WRITE)
        _refuse_uneditable_fields(fields)
        contact = Contact(**fields)
        contact.full_clean()
        with audited_transaction(self._audit_actor):
            contact.save()
        return contact

    def update_contact(self, contact_id: int, changes: Mapping[str, object]) -> Contact:
        """Change the given fields of one Contact and leave the rest as they are."""
        self.require(CONTACT_WRITE)
        _refuse_uneditable_fields(changes)
        with audited_transaction(self._audit_actor):
            contact = _find(Contact.objects.select_for_update(), contact_id, ContactNotFoundError)
            for field_name, value in changes.items():
                setattr(contact, field_name, value)
            contact.full_clean()
            contact.save(update_fields=list(changes))
        return contact

    def get_contact(self, contact_id: int) -> Contact:
        self.require(CONTACT_READ)
        return _find(Contact.objects.all(), contact_id, ContactNotFoundError)

    def contact_history(self, contact_id: int) -> list[AuditEntry]:
        """Return the audit trail of one Contact, oldest first."""
        self.require(CONTACT_READ)
        return list(AuditEntry.objects.filter(contact_id=contact_id).order_by("sequence"))

    def list_permissions(self) -> dict[str, str]:
        """Return every Permission a Role may hold, with its description."""
        self.require(ACCESS_MANAGE)
        return permission_catalogue()

    def list_roles(self) -> list[Role]:
        self.require(ACCESS_MANAGE)
        return list(Role.objects.order_by("-is_preset", "name"))

    def get_role(self, role_id: int) -> Role:
        self.require(ACCESS_MANAGE)
        return _find(Role.objects.all(), role_id, NotFoundError)

    def create_role(self, name: str, permissions: Collection[str]) -> Role:
        self.require(ACCESS_MANAGE)
        return self._save_new_role(Role(name=name, permissions=sorted(set(permissions))))

    def clone_role(self, role_id: int, name: str) -> Role:
        """Copy a Role's Permissions into a new, editable Role. This is how presets change."""
        self.require(ACCESS_MANAGE)
        source = _find(Role.objects.all(), role_id, NotFoundError)
        clone = Role(name=name, permissions=list(source.permissions), cloned_from=source)
        return self._save_new_role(clone)

    def update_role(self, role_id: int, name: str, permissions: Collection[str]) -> Role:
        """Rename a Role and replace its Permissions. A preset Role is refused."""
        self.require(ACCESS_MANAGE)
        with audited_transaction(self._audit_actor):
            role = _find(Role.objects.select_for_update(), role_id, NotFoundError)
            if role.is_preset:
                raise ValidationError("Preset Roles are read-only. Clone the Role to change it.")
            role.name = name
            role.permissions = sorted(set(permissions))
            _validate_role(role)
            role.save()
        return role

    def _save_new_role(self, role: Role) -> Role:
        _validate_role(role)
        with audited_transaction(self._audit_actor):
            role.save()
        return role

    def list_groups(self) -> list[Group]:
        self.require(ACCESS_MANAGE)
        return list(Group.objects.order_by("name").prefetch_related("roles", "members"))

    def get_group(self, group_id: int) -> Group:
        self.require(ACCESS_MANAGE)
        return _find(Group.objects.prefetch_related("roles", "members"), group_id, NotFoundError)

    def create_group(
        self, name: str, role_ids: Collection[int], member_ids: Collection[int]
    ) -> Group:
        self.require(ACCESS_MANAGE)
        roles, members = _roles_and_users(role_ids, member_ids)
        with audited_transaction(self._audit_actor):
            return _save_group(Group(name=name), roles, members)

    def update_group(
        self, group_id: int, name: str, role_ids: Collection[int], member_ids: Collection[int]
    ) -> Group:
        """Rename a Group and replace its Roles and members."""
        self.require(ACCESS_MANAGE)
        roles, members = _roles_and_users(role_ids, member_ids)
        with audited_transaction(self._audit_actor):
            group = _find(Group.objects.select_for_update(), group_id, NotFoundError)
            group.name = name
            return _save_group(group, roles, members)

    def list_users(self) -> list[User]:
        """Return the active users an Admin can add to a Group."""
        self.require(ACCESS_MANAGE)
        return list(User.objects.filter(is_active=True).order_by("username"))

    def list_notices(self) -> list[Notice]:
        """Return the notices no Admin has dismissed yet, newest first."""
        self.require(ACCESS_MANAGE)
        return list(Notice.objects.filter(dismissed=False).order_by("-created_at", "-id"))

    def dismiss_notice(self, notice_id: int) -> None:
        self.require(ACCESS_MANAGE)
        with audited_transaction(self._audit_actor):
            notice = _find(Notice.objects.select_for_update(), notice_id, NotFoundError)
            notice.dismissed = True
            notice.save()

    def list_plugins(self) -> list[PluginStatus]:
        self.require(PLUGIN_MANAGE)
        return plugin_lifecycle.plugin_statuses()

    def get_plugin(self, name: str) -> PluginStatus:
        self.require(PLUGIN_MANAGE)
        status = next((s for s in plugin_lifecycle.plugin_statuses() if s.name == name), None)
        if status is None:
            raise NotFoundError(name)
        return status

    def install_plugin(self, name: str, *, accept_full_access: bool = False) -> None:
        """Install a plugin and create its preset Roles.

        A third-party Feature plugin can read and change all data, so it installs only when
        the Admin accepts that warning.
        """
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.install(plugin, accept_full_access=accept_full_access)

    def enable_plugin(self, name: str) -> None:
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.enable(plugin)

    def disable_plugin(self, name: str) -> None:
        """Stop a plugin's Permissions granting anything. Its data and Roles stay."""
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.disable(plugin)

    def export_plugin_data(self, name: str) -> str:
        """Return every row of the plugin's own tables, as JSON."""
        self.require(PLUGIN_MANAGE)
        return plugin_lifecycle.export_data(_runnable_plugin(name))

    def remove_plugin(self, name: str, *, accept_data_loss: bool = False) -> None:
        """Delete a plugin's data, preset Roles, and Permissions, then uninstall it.

        It removes nothing unless the Admin accepts the retention warning.
        """
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.remove(plugin, accept_data_loss=accept_data_loss)


def _runnable_plugin(name: str) -> DiscoveredPlugin:
    """Find a plugin that discovery accepted. A refused plugin's refusal becomes the error."""
    plugin = accepted_plugin(name)
    if plugin is not None:
        return plugin
    refused = next((p for p in plugin_lifecycle.discovered_plugins() if p.name == name), None)
    if refused is None:
        raise NotFoundError(name)
    raise ValidationError(refused.refusal)


def _find[Record: Contact | Role | Group | Notice](
    records: QuerySet[Record], record_id: int, not_found: type[NotFoundError]
) -> Record:
    try:
        return records.get(pk=record_id)
    except records.model.DoesNotExist as error:
        raise not_found(record_id) from error


def _validate_role(role: Role) -> None:
    role.full_clean()
    refuse_unknown_permissions(role.permissions, permission_catalogue())


def _save_group(group: Group, roles: list[Role], members: list[User]) -> Group:
    group.full_clean()
    group.save()
    group.roles.set(roles)
    group.members.set(members)
    return group


def _roles_and_users(
    role_ids: Collection[int], member_ids: Collection[int]
) -> tuple[list[Role], list[User]]:
    """Look up a Group's Roles and members, and refuse any id that matches nothing."""
    roles = list(Role.objects.filter(pk__in=role_ids))
    members = list(User.objects.filter(pk__in=member_ids))
    if len(roles) < len(set(role_ids)):
        raise ValidationError({"role_ids": "A chosen Role does not exist."})
    if len(members) < len(set(member_ids)):
        raise ValidationError({"member_ids": "A chosen user does not exist."})
    return roles, members


def _refuse_uneditable_fields(fields: Mapping[str, object]) -> None:
    uneditable = set(fields) - set(EDITABLE_CONTACT_FIELDS)
    if uneditable:
        raise ValidationError({name: "Staff cannot set this field." for name in uneditable})
