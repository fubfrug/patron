"""Server-rendered pages where staff create, view, and edit Contacts and their notes.

Every read and write goes through `Crm`, so each page shows only what the user may see and
offers only the fields the user may write.
"""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.crm import Crm
from patron.core.models import Contact
from patron.core.permissions import CONTACT_READ_SENSITIVE


def contact_form_class(crm: Crm) -> type[forms.ModelForm]:
    """Return a form for the Contact fields the actor may write. `Crm` does the write."""
    return forms.modelform_factory(Contact, fields=crm.writable_contact_fields())


class NoteForm(forms.Form):
    text = forms.CharField(label="Note", widget=forms.Textarea(attrs={"rows": 3}))
    sensitive = forms.BooleanField(label="Sensitive", required=False)


def note_form(crm: Crm, data: object = None) -> NoteForm:
    """Return the add-a-note form. Only a user who can write Sensitive notes gets the box."""
    form = NoteForm(data)
    if CONTACT_READ_SENSITIVE not in crm.permissions():
        del form.fields["sensitive"]
    return form


@login_required
def new_contact_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    form = contact_form_class(crm)(request.POST or None)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form})
    contact = crm.create_contact(form.cleaned_data)
    return redirect("contact", contact_id=contact.id)


@login_required
def contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    return _render_contact(request, crm, contact_id, note_form(crm))


@login_required
@require_POST
def add_note_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    form = note_form(crm, request.POST)
    if not form.is_valid():
        return _render_contact(request, crm, contact_id, form)
    sensitive = form.cleaned_data.get("sensitive", False)
    crm.add_note(contact_id, form.cleaned_data["text"], sensitive=sensitive)
    return redirect("contact", contact_id=contact_id)


def _render_contact(
    request: HttpRequest, crm: Crm, contact_id: int, form: NoteForm
) -> HttpResponse:
    contact = crm.get_contact(contact_id)
    return render(request, "core/contact.html", {"contact": contact, "note_form": form})


@login_required
def edit_contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    form = contact_form_class(crm)(request.POST or None, initial=dict(contact.fields))
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form, "contact": contact})
    changes = {name: form.cleaned_data[name] for name in form.changed_data}
    crm.update_contact(contact_id, changes)
    return redirect("contact", contact_id=contact_id)
