"""Server-rendered pages where staff create, view, and edit Contacts and their notes.

Every read and write goes through `Crm`, so each page shows only what the user may see and
offers only the fields the user may write.
"""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.contact_fields import (
    CORE_CONTACT_FIELDS,
    CUSTOM_VALUE_MAX_LENGTH,
)
from patron.core.contact_layout import arrange, offered_items
from patron.core.crm import Crm
from patron.core.models import Contact


def contact_form_class(crm: Crm) -> type[forms.ModelForm]:
    """Return a form for the Contact fields the actor may write. `Crm` does the write.

    The core fields come from the model. Each custom field is a text box after them.
    """
    writable = crm.writable_contact_fields()
    core_form = forms.modelform_factory(
        Contact, fields=[name for name in writable if name in CORE_CONTACT_FIELDS]
    )
    custom_boxes = {
        name: forms.CharField(label=item.label, max_length=CUSTOM_VALUE_MAX_LENGTH, required=False)
        for name, item in offered_items().items()
        if name in writable and name not in CORE_CONTACT_FIELDS
    }
    return type("ContactForm", (core_form,), custom_boxes)


class NoteForm(forms.Form):
    """The add-a-note form.

    The page shows the Sensitive box only to a user who may write Sensitive notes. The form
    still reads the box from every request, so `Crm` refuses a Sensitive note from anyone
    else instead of saving it as Standard.
    """

    text = forms.CharField(label="Note", widget=forms.Textarea(attrs={"rows": 3}))
    sensitive = forms.BooleanField(label="Sensitive", required=False)


@login_required
def new_contact_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    form = contact_form_class(crm)(request.POST or None)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form})
    try:
        contact = crm.create_contact(form.cleaned_data)
    except ValidationError as error:
        # A required field the user may not write, such as a Sensitive name, has no input.
        form.add_error(None, error.messages)
        return render(request, "core/contact_form.html", {"form": form})
    return redirect("contact", contact_id=contact.id)


@login_required
def contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    return _render_contact(request, crm, contact_id, NoteForm())


@login_required
@require_POST
def add_note_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    form = NoteForm(request.POST)
    if not form.is_valid():
        return _render_contact(request, crm, contact_id, form)
    crm.add_note(contact_id, form.cleaned_data["text"], sensitive=form.cleaned_data["sensitive"])
    return redirect("contact", contact_id=contact_id)


def _render_contact(
    request: HttpRequest, crm: Crm, contact_id: int, form: NoteForm
) -> HttpResponse:
    contact = crm.get_contact(contact_id)
    # A reader who may not see the kind gets the person layout, so the layout can't hint at it.
    kind = contact.fields.get("kind", Contact.Kind.PERSON)
    context = {
        "contact": contact,
        "sections": arrange(contact, crm.contact_layout(kind)),
        "note_form": form,
        "can_write_sensitive": crm.can_read_sensitive(),
    }
    return render(request, "core/contact.html", context)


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
