"""`Crm`: the core's typed interface, obtained for one actor (ADR 0006).

Every core operation goes through a `Crm`. Each one first checks that the actor holds its
Permission. A write then validates its input and runs inside a transaction that names the
actor, so the audit triggers can record who made the change.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Q, QuerySet
from django.http import Http404
from django.utils import timezone

from patron.core import plugin_lifecycle
from patron.core.audit_actor import audited_transaction, user_actor
from patron.core.contact_record import (
    ContactRecord,
    NoteRecord,
    contact_record,
    hidden_field_names,
    visible_history,
)
from patron.core.invitations import new_token, send_invitation_email
from patron.core.models import (
    AuditEntry,
    Contact,
    Group,
    Invitation,
    Note,
    Notice,
    Role,
    SensitiveField,
)
from patron.core.permissions import (
    ACCESS_MANAGE,
    CONTACT_READ,
    CONTACT_READ_SENSITIVE,
    CONTACT_WRITE,
    PLUGIN_MANAGE,
    PermissionDeniedError,
    permission_prefix,
)
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_lifecycle import PluginStatus
from patron.core.plugin_registry import find_plugin, granting_prefixes, permission_catalogue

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
        self._audit_actor = user_actor(actor)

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

    def two_step_required(self) -> bool:
        """Return whether a Role the actor holds requires two-step sign-in."""
        return Role.objects.filter(groups__members=self._actor, requires_two_step=True).exists()

    def require(self, permission: str) -> None:
        """Raise `PermissionDeniedError` unless the actor holds the Permission (pipeline step 1)."""
        if permission not in self.permissions():
            raise PermissionDeniedError(permission)

    def create_contact(self, fields: Mapping[str, object]) -> ContactRecord:
        self._require_writable(fields)
        contact = Contact(**fields)
        contact.full_clean()
        with audited_transaction(self._audit_actor):
            contact.save()
        return self._record(contact)

    def update_contact(self, contact_id: int, changes: Mapping[str, object]) -> ContactRecord:
        """Change the given fields of one Contact and leave the rest as they are."""
        self._require_writable(changes)
        with audited_transaction(self._audit_actor):
            contact = _find(Contact.objects.select_for_update(), contact_id, ContactNotFoundError)
            for field_name, value in changes.items():
                setattr(contact, field_name, value)
            contact.full_clean()
            contact.save(update_fields=list(changes))
        return self._record(contact)

    def get_contact(self, contact_id: int) -> ContactRecord:
        self.require(CONTACT_READ)
        return self._record(_find(Contact.objects.all(), contact_id, ContactNotFoundError))

    def writable_contact_fields(self) -> tuple[str, ...]:
        """Return the Contact fields the actor may set, in the order the pages show them."""
        self.require(CONTACT_WRITE)
        hidden = hidden_field_names(can_read_sensitive=self.can_read_sensitive())
        return tuple(name for name in EDITABLE_CONTACT_FIELDS if name not in hidden)

    def add_note(self, contact_id: int, text: str, *, sensitive: bool = False) -> NoteRecord:
        """Add a note to a Contact, written now by the actor. Older notes stay as they are.

        A Sensitive note also needs `core:contact.read_sensitive`, which covers writing
        Sensitive data as well as reading it.
        """
        self.require(CONTACT_WRITE)
        if sensitive:
            self.require(CONTACT_READ_SENSITIVE)
        contact = _find(Contact.objects.all(), contact_id, ContactNotFoundError)
        note = Note(contact=contact, author=self._actor, text=text, is_sensitive=sensitive)
        note.full_clean()
        with audited_transaction(self._audit_actor):
            note.save()
        return NoteRecord.from_note(note)

    def set_field_sensitive(self, field_name: str, *, sensitive: bool) -> None:
        """Mark a Contact field Sensitive, or Standard again."""
        self.require(ACCESS_MANAGE)
        if field_name not in EDITABLE_CONTACT_FIELDS:
            raise ValidationError({"field_name": f"{field_name} cannot be marked Sensitive."})
        with audited_transaction(self._audit_actor):
            if sensitive:
                SensitiveField.objects.get_or_create(field_name=field_name)
            else:
                SensitiveField.objects.filter(field_name=field_name).delete()

    def _require_writable(self, fields: Mapping[str, object]) -> None:
        """Check that the actor may write these Contact fields, Sensitive ones included."""
        self.require(CONTACT_WRITE)
        _refuse_uneditable_fields(fields)
        hidden = hidden_field_names(can_read_sensitive=self.can_read_sensitive())
        if not hidden.isdisjoint(fields):
            raise PermissionDeniedError(CONTACT_READ_SENSITIVE)

    def can_read_sensitive(self) -> bool:
        """Say whether the actor may read, and so also write, Sensitive fields and notes."""
        return CONTACT_READ_SENSITIVE in self.permissions()

    def _record(self, contact: Contact) -> ContactRecord:
        return contact_record(
            contact, EDITABLE_CONTACT_FIELDS, can_read_sensitive=self.can_read_sensitive()
        )

    def contact_history(self, contact_id: int) -> list[AuditEntry]:
        """Return the audit trail of one Contact, oldest first."""
        self.require(CONTACT_READ)
        entries = list(AuditEntry.objects.filter(contact_id=contact_id).order_by("sequence"))
        return visible_history(entries, can_read_sensitive=self.can_read_sensitive())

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

    def create_role(
        self, name: str, permissions: Collection[str], requires_two_step: bool = False
    ) -> Role:
        self.require(ACCESS_MANAGE)
        role = Role(name=name, permissions=list(permissions), requires_two_step=requires_two_step)
        return self._save_new_role(role)

    def clone_role(self, role_id: int, name: str) -> Role:
        """Copy a Role's Permissions into a new, editable Role. This is how presets change."""
        self.require(ACCESS_MANAGE)
        source = _find(Role.objects.all(), role_id, NotFoundError)
        clone = Role(
            name=name,
            permissions=list(source.permissions),
            requires_two_step=source.requires_two_step,
            cloned_from=source,
        )
        return self._save_new_role(clone)

    def update_role(
        self,
        role_id: int,
        name: str,
        permissions: Collection[str],
        *,
        requires_two_step: bool,
    ) -> Role:
        """Replace a Role's name, Permissions, and two-step requirement. A preset is refused."""
        self.require(ACCESS_MANAGE)
        with audited_transaction(self._audit_actor):
            role = _find(Role.objects.select_for_update(), role_id, NotFoundError)
            if role.is_preset:
                raise ValidationError("Preset Roles are read-only. Clone the Role to change it.")
            role.name = name
            role.permissions = list(permissions)
            role.requires_two_step = requires_two_step
            role.full_clean()
            role.save()
        return role

    def _save_new_role(self, role: Role) -> Role:
        role.full_clean()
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

    def list_invitations(self) -> list[Invitation]:
        """Return the invitations nobody has accepted yet, expired ones included."""
        self.require(ACCESS_MANAGE)
        return list(Invitation.objects.filter(accepted_at__isnull=True).order_by("email"))

    def invite(self, email: str, link_for: Callable[[str], str]) -> Invitation:
        """Invite an email address to create a local account, and send the invitation email.

        Inviting an address again replaces its link. `link_for` turns the link's secret token
        into the full URL the email shows. If the email can't be sent, nothing is saved.
        """
        self.require(ACCESS_MANAGE)
        email = email.strip().lower()
        _refuse_address_unfit_for_account(email)
        token, token_hash = new_token()
        with audited_transaction(self._audit_actor):
            invitation = Invitation.objects.select_for_update().filter(
                email=email
            ).first() or Invitation(email=email)
            invitation.token_hash = token_hash
            invitation.invited_at = timezone.now()
            invitation.accepted_at = None
            invitation.full_clean()
            invitation.save()
            send_invitation_email(email, link_for(token))
        return invitation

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
        statuses = plugin_lifecycle.plugin_statuses()
        status = next((status for status in statuses if status.name == name), None)
        if status is None:
            raise NotFoundError(name)
        return status

    def install_plugin(self, name: str, *, accept_full_access: bool = False) -> PluginStatus:
        """Install a plugin and create its preset Roles.

        A third-party Feature plugin can read and change all data, so it installs only when
        the Admin accepts that warning.
        """
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.install(plugin, accept_full_access=accept_full_access)
        return self.get_plugin(name)

    def enable_plugin(self, name: str) -> PluginStatus:
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.enable(plugin)
        return self.get_plugin(name)

    def disable_plugin(self, name: str) -> PluginStatus:
        """Stop a plugin's Permissions granting anything. Its data and Roles stay."""
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.disable(plugin)
        return self.get_plugin(name)

    def export_plugin_data(self, name: str) -> str:
        """Return every row of the plugin's own tables, as JSON."""
        self.require(PLUGIN_MANAGE)
        return plugin_lifecycle.export_data(_runnable_plugin(name))

    def remove_plugin(self, name: str, *, accept_data_loss: bool = False) -> PluginStatus:
        """Delete a plugin's data, preset Roles, and Permissions, then uninstall it.

        It removes nothing unless the Admin accepts the retention warning.
        """
        self.require(PLUGIN_MANAGE)
        plugin = _runnable_plugin(name)
        with audited_transaction(self._audit_actor):
            plugin_lifecycle.remove(plugin, accept_data_loss=accept_data_loss)
        return self.get_plugin(name)


def _refuse_address_unfit_for_account(email: str) -> None:
    """Refuse an address that has an account, or that is too long to become a username."""
    username_length = User._meta.get_field("username").max_length
    if len(email) > username_length:
        message = f"This address is too long. It must be {username_length} characters or fewer."
        raise ValidationError({"email": message})
    if User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exists():
        raise ValidationError({"email": "This address already has an account."})


def _runnable_plugin(name: str) -> DiscoveredPlugin:
    """Find a plugin that discovery accepted. A refused plugin's refusal becomes the error."""
    plugin = find_plugin(name)
    if plugin is None:
        raise NotFoundError(name)
    if not plugin.accepted:
        raise ValidationError(plugin.refusal)
    return plugin


def _find[Record: Contact | Role | Group | Notice](
    records: QuerySet[Record], record_id: int, not_found: type[NotFoundError]
) -> Record:
    try:
        return records.get(pk=record_id)
    except records.model.DoesNotExist as error:
        raise not_found(record_id) from error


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
