"""Admin pages that manage Roles, Groups, and Group membership through `Crm` (ADR 0005).

Every page calls `Crm` before it shows anything, so an actor without `core:access.manage`
gets the plain 403 page.
"""

from __future__ import annotations

from collections.abc import Callable

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.crm import Crm, NotFoundError
from patron.core.models import Group, Role
from patron.core.permissions import ACCESS_MANAGE, PERMISSIONS


class RoleForm(forms.Form):
    name = forms.CharField(max_length=100)
    permissions = forms.MultipleChoiceField(
        choices=PERMISSIONS.items(), widget=forms.CheckboxSelectMultiple, required=False
    )


class CloneRoleForm(forms.Form):
    name = forms.CharField(max_length=100, label="Name of the clone")


class GroupForm(forms.Form):
    """Shows the Roles and users the actor's `Crm` lists. `Crm` checks the ids again."""

    name = forms.CharField(max_length=100)
    roles = forms.TypedMultipleChoiceField(
        coerce=int, widget=forms.CheckboxSelectMultiple, required=False
    )
    members = forms.TypedMultipleChoiceField(
        coerce=int, widget=forms.CheckboxSelectMultiple, required=False
    )

    def __init__(self, crm: Crm, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["roles"].choices = [(role.id, role.name) for role in crm.list_roles()]
        self.fields["members"].choices = [(user.id, user.username) for user in crm.list_users()]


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
    role = _or_404(crm.get_role, role_id)
    form = RoleForm(request.POST or None, initial=_role_initial(role))
    saved = _save_or_add_errors(form, lambda data: crm.update_role(role_id, **data))
    if saved is not None:
        return redirect("role", role_id=role_id)
    context = {"role": role, "form": form, "clone_form": CloneRoleForm()}
    return render(request, "core/role.html", context)


@require_POST
@login_required
def clone_role_page(request: HttpRequest, role_id: int) -> HttpResponse:
    crm = Crm(request.user)
    role = _or_404(crm.get_role, role_id)
    clone_form = CloneRoleForm(request.POST)
    clone = _save_or_add_errors(clone_form, lambda data: crm.clone_role(role_id, **data))
    if clone is not None:
        return redirect("role", role_id=clone.id)
    context = {
        "role": role,
        "form": RoleForm(initial=_role_initial(role)),
        "clone_form": clone_form,
    }
    return render(request, "core/role.html", context)


@login_required
def groups_page(request: HttpRequest) -> HttpResponse:
    return render(request, "core/groups.html", {"groups": Crm(request.user).list_groups()})


@login_required
def new_group_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    form = GroupForm(crm, request.POST or None)
    group = _save_or_add_errors(form, lambda data: crm.create_group(**_group_arguments(data)))
    if group is None:
        return render(request, "core/group_form.html", {"form": form})
    return redirect("group", group_id=group.id)


@login_required
def group_page(request: HttpRequest, group_id: int) -> HttpResponse:
    crm = Crm(request.user)
    group = _or_404(crm.get_group, group_id)
    form = GroupForm(crm, request.POST or None, initial=_group_initial(group))
    saved = _save_or_add_errors(
        form, lambda data: crm.update_group(group_id, **_group_arguments(data))
    )
    if saved is not None:
        return redirect("group", group_id=group_id)
    return render(request, "core/group_form.html", {"form": form, "group": group})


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


def _or_404[Record: Role | Group](find: Callable[[int], Record], record_id: int) -> Record:
    try:
        return find(record_id)
    except NotFoundError as error:
        raise Http404("No record has this id.") from error


def _role_initial(role: Role) -> dict[str, object]:
    return {"name": role.name, "permissions": role.permissions}


def _group_initial(group: Group) -> dict[str, object]:
    return {
        "name": group.name,
        "roles": [role.id for role in group.roles.all()],
        "members": [user.id for user in group.members.all()],
    }


def _group_arguments(data: dict[str, object]) -> dict[str, object]:
    return {"name": data["name"], "role_ids": data["roles"], "member_ids": data["members"]}
