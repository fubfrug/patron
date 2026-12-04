"""Admin pages that install, disable, enable, export, and remove plugins through `Crm`.

Each page calls `Crm` first, so an actor without `core:plugin.manage` gets the plain 403 page.
Each warning shows on the page before the Admin acts. `Crm` refuses the action again unless
the Admin ticks the box that accepts the warning.
"""

from __future__ import annotations

from collections.abc import Callable

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.crm import Crm
from patron.core.plugin_lifecycle import (
    NOT_INSTALLED,
    PluginStatus,
    full_access_warning,
    removal_warning,
)


class InstallForm(forms.Form):
    accept_full_access = forms.BooleanField(
        label="I understand that this plugin can read and change all data.", required=False
    )


class RemoveForm(forms.Form):
    accept_data_loss = forms.BooleanField(
        label="I understand that removing this plugin deletes its data for good.", required=False
    )


@login_required
def plugins_page(request: HttpRequest) -> HttpResponse:
    return render(request, "core/plugins.html", {"plugins": Crm(request.user).list_plugins()})


@login_required
def plugin_page(request: HttpRequest, name: str) -> HttpResponse:
    return _render_plugin(request, Crm(request.user), name, InstallForm(), RemoveForm())


@require_POST
@login_required
def install_plugin_page(request: HttpRequest, name: str) -> HttpResponse:
    crm = Crm(request.user)
    form = InstallForm(request.POST)
    if _act_or_add_errors(form, lambda data: crm.install_plugin(name, **data)):
        return redirect("plugin", name=name)
    return _render_plugin(request, crm, name, form, RemoveForm())


@require_POST
@login_required
def remove_plugin_page(request: HttpRequest, name: str) -> HttpResponse:
    crm = Crm(request.user)
    form = RemoveForm(request.POST)
    if _act_or_add_errors(form, lambda data: crm.remove_plugin(name, **data)):
        return redirect("plugin", name=name)
    return _render_plugin(request, crm, name, InstallForm(), form)


@require_POST
@login_required
def disable_plugin_page(request: HttpRequest, name: str) -> HttpResponse:
    Crm(request.user).disable_plugin(name)
    return redirect("plugin", name=name)


@require_POST
@login_required
def enable_plugin_page(request: HttpRequest, name: str) -> HttpResponse:
    Crm(request.user).enable_plugin(name)
    return redirect("plugin", name=name)


@login_required
def export_plugin_page(request: HttpRequest, name: str) -> HttpResponse:
    exported = Crm(request.user).export_plugin_data(name)
    response = HttpResponse(exported, content_type="application/json")
    response["Content-Disposition"] = f'attachment; filename="{name}-export.json"'
    return response


def _act_or_add_errors(form: forms.Form, act: Callable[[dict[str, object]], None]) -> bool:
    """Run the action with the form's data. Show a refusal from `Crm` on the form."""
    if not form.is_valid():
        return False
    try:
        act(form.cleaned_data)
    except ValidationError as error:
        form.add_error(None, error)
        return False
    return True


def _render_plugin(
    request: HttpRequest, crm: Crm, name: str, install_form: InstallForm, remove_form: RemoveForm
) -> HttpResponse:
    plugin = crm.get_plugin(name)
    installed = plugin.state != NOT_INSTALLED
    context = {
        "plugin": plugin,
        "installed": installed,
        "install_warning": "" if installed else _install_warning(plugin),
        "removal_warning": removal_warning(plugin) if installed else "",
        "install_form": install_form,
        "remove_form": remove_form,
    }
    return render(request, "core/plugin.html", context)


def _install_warning(plugin: PluginStatus) -> str:
    return full_access_warning(plugin.name) if plugin.needs_full_access_warning else ""
