"""Access administration on `Crm`: Roles, Groups, users, Invitations, and notices.

`Crm` inherits these operations. Each one needs `core:access.manage`.
"""

from __future__ import annotations

from collections.abc import Callable, Collection

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from patron.core.audit_actor import audited_transaction
from patron.core.invitations import new_token, send_invitation_email
from patron.core.models import Group, Invitation, Notice, Role
from patron.core.permissions import ACCESS_MANAGE
from patron.core.plugin_registry import permission_catalogue
from patron.core.record_lookup import NotFoundError, find_record


class AccessAdministration:
    """The Admin's operations on Roles, Groups, users, Invitations, and notices.

    `Crm` supplies the actor: `_audit_actor` and the Permission check in `require`.
    """

    _audit_actor: str

    def require(self, permission: str) -> None:
        raise NotImplementedError

    def list_permissions(self) -> dict[str, str]:
        """Return every Permission a Role may hold, with its description."""
        self.require(ACCESS_MANAGE)
        return permission_catalogue()

    def list_roles(self) -> list[Role]:
        self.require(ACCESS_MANAGE)
        return list(Role.objects.order_by("-is_preset", "name"))

    def get_role(self, role_id: int) -> Role:
        self.require(ACCESS_MANAGE)
        return find_record(Role.objects.all(), role_id, NotFoundError)

    def create_role(
        self, name: str, permissions: Collection[str], requires_two_step: bool = False
    ) -> Role:
        self.require(ACCESS_MANAGE)
        role = Role(name=name, permissions=list(permissions), requires_two_step=requires_two_step)
        return self._save_new_role(role)

    def clone_role(self, role_id: int, name: str) -> Role:
        """Copy a Role's Permissions into a new, editable Role. This is how presets change."""
        self.require(ACCESS_MANAGE)
        source = find_record(Role.objects.all(), role_id, NotFoundError)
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
            role = find_record(Role.objects.select_for_update(), role_id, NotFoundError)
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
        return find_record(
            Group.objects.prefetch_related("roles", "members"), group_id, NotFoundError
        )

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
            group = find_record(Group.objects.select_for_update(), group_id, NotFoundError)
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
            notice = find_record(Notice.objects.select_for_update(), notice_id, NotFoundError)
            notice.dismissed = True
            notice.save()


def _refuse_address_unfit_for_account(email: str) -> None:
    """Refuse an address that has an account, or that is too long to become a username."""
    username_length = User._meta.get_field("username").max_length
    if len(email) > username_length:
        message = f"This address is too long. It must be {username_length} characters or fewer."
        raise ValidationError({"email": message})
    if User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exists():
        raise ValidationError({"email": "This address already has an account."})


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
