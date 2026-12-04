"""Admin pages that manage Roles, Groups, Group membership, and Invitations through `Crm`.

Every page calls `Crm` before it shows anything, so an actor without `core:access.manage`
gets the plain 403 page. `Crm` also checks lengths and unique names, so the forms don't.
"""

from __future__ import annotations

from collections.abc import Callable

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from patron.core.crm import Crm
from patron.core.models import Group, Role
from patron.core.permissions import ACCESS_MANAGE, PERMISSIONS


class RoleForm(forms.Form):
    name = forms.CharField()
    permissions = forms.MultipleChoiceField(
        choices=PERMISSIONS.items(), widget=forms.CheckboxSelectMultiple, required=False
    )
    requires_two_step = forms.BooleanField(label="Require two-step sign-in", required=False)


class CloneRoleForm(forms.Form):
    name = forms.CharField(label="Name of the clone")


class InvitationForm(forms.Form):
    email = forms.EmailField()


class GroupForm(forms.Form):
    """Shows the Roles and users the actor's `Crm` lists. `Crm` checks the ids again."""

    name = forms.CharField()
    role_ids = forms.TypedMultipleChoiceField(
        label="Roles", coerce=int, widget=forms.CheckboxSelectMultiple, required=False
    )
    member_ids = forms.TypedMultipleChoiceField(
        label="Members", coerce=int, widget=forms.CheckboxSelectMultiple, required=False
    )
    directory_groups = forms.CharField(
        label="Directory groups",
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        help_text=(
            "One per line, as your sign-in provider names them. When this lists any, each"
            " sign-in through the provider adds or removes members to match the directory."
        ),
    )

    def clean_directory_groups(self) -> list[str]:
        return self.cleaned_data["directory_groups"].splitlines()

    def __init__(self, crm: Crm, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["role_ids"].choices = [(role.id, role.name) for role in crm.list_roles()]
        self.fields["member_ids"].choices = [(user.id, user.username) for user in crm.list_users()]


@login_required
def roles_page(request: HttpRequest) -> HttpResponse:
    return render(request, "core/roles.html", {"roles": Crm(request.user).list_roles()})


@login_required
def new_role_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    crm.require(ACCESS_MANAGE)
    form = RoleForm(request.POST or None)
    role = _save_or_add_errors(form, lambda data: crm.create_role(**data))
    if role is None:
        return render(request, "core/role_form.html", {"form": form})
    return redirect("role", role_id=role.id)


@login_required
def role_page(request: HttpRequest, role_id: int) -> HttpResponse:
    crm = Crm(request.user)
    role = crm.get_role(role_id)
    form = RoleForm(request.POST or None, initial=_role_initial(role))
    saved = _save_or_add_errors(form, lambda data: crm.update_role(role_id, **data))
    if saved is not None:
        return redirect("role", role_id=role_id)
    return _render_role(request, role, form, CloneRoleForm())


@require_POST
@login_required
def clone_role_page(request: HttpRequest, role_id: int) -> HttpResponse:
    crm = Crm(request.user)
    role = crm.get_role(role_id)
    clone_form = CloneRoleForm(request.POST)
    clone = _save_or_add_errors(clone_form, lambda data: crm.clone_role(role_id, **data))
    if clone is not None:
        return redirect("role", role_id=clone.id)
    return _render_role(request, role, RoleForm(initial=_role_initial(role)), clone_form)


@login_required
def groups_page(request: HttpRequest) -> HttpResponse:
    return render(request, "core/groups.html", {"groups": Crm(request.user).list_groups()})


@login_required
def new_group_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    crm.require(ACCESS_MANAGE)
    form = GroupForm(crm, request.POST or None)
    group = _save_or_add_errors(form, lambda data: crm.create_group(**data))
    if group is None:
        return render(request, "core/group_form.html", {"form": form})
    return redirect("group", group_id=group.id)


@login_required
def group_page(request: HttpRequest, group_id: int) -> HttpResponse:
    crm = Crm(request.user)
    group = crm.get_group(group_id)
    form = GroupForm(crm, request.POST or None, initial=_group_initial(group))
    saved = _save_or_add_errors(form, lambda data: crm.update_group(group_id, **data))
    if saved is not None:
        return redirect("group", group_id=group_id)
    return render(request, "core/group_form.html", {"form": form, "group": group})


@login_required
def invitations_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    form = InvitationForm(request.POST or None)

    def link_for(token: str) -> str:
        return request.build_absolute_uri(reverse("accept_invitation", args=[token]))

    invited = _save_or_add_errors(form, lambda data: crm.invite(data["email"], link_for))
    if invited is not None:
        return redirect("invitations")
    context = {"form": form, "invitations": crm.list_invitations()}
    return render(request, "core/invitations.html", context)


def _save_or_add_errors[Saved](
    form: forms.Form, save: Callable[[dict[str, object]], Saved]
) -> Saved | None:
    """Save a bound, valid form through `Crm`. Show a refusal from `Crm` on the form.

    Returns None when there is nothing saved: an unbound form, an invalid one, or a refusal.
    """
    if not form.is_valid():
        return None
    try:
        return save(form.cleaned_data)
    except ValidationError as error:
        form.add_error(None, error)
        return None


def _render_role(
    request: HttpRequest, role: Role, form: RoleForm, clone_form: CloneRoleForm
) -> HttpResponse:
    context = {"role": role, "form": form, "clone_form": clone_form}
    return render(request, "core/role.html", context)


def _role_initial(role: Role) -> dict[str, object]:
    return {
        "name": role.name,
        "permissions": role.permissions,
        "requires_two_step": role.requires_two_step,
    }


def _group_initial(group: Group) -> dict[str, object]:
    return {
        "name": group.name,
        "role_ids": [role.id for role in group.roles.all()],
        "member_ids": [user.id for user in group.members.all()],
        "directory_groups": "\n".join(group.directory_groups),
    }
