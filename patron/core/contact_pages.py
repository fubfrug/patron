"""Server-rendered pages where staff create, view, and edit Contacts through `Crm`."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.core.crm import EDITABLE_CONTACT_FIELDS, ContactNotFoundError, Crm
from patron.core.models import Contact


class ContactForm(forms.ModelForm):
    """Renders and checks the Contact fields. `Crm` does the write, never `form.save()`."""

    class Meta:
        model = Contact
        fields = EDITABLE_CONTACT_FIELDS


@login_required
def new_contact_page(request: HttpRequest) -> HttpResponse:
    form = ContactForm(request.POST or None)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form})
    contact = Crm(request.user).create_contact(form.cleaned_data)
    return redirect("contact", contact_id=contact.id)


@login_required
def contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    contact = _contact_or_404(Crm(request.user), contact_id)
    return render(request, "core/contact.html", {"contact": contact})


@login_required
def edit_contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    contact = _contact_or_404(crm, contact_id)
    form = ContactForm(request.POST or None, instance=contact)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form, "contact": contact})
    changes = {name: form.cleaned_data[name] for name in form.changed_data}
    crm.update_contact(contact_id, changes)
    return redirect("contact", contact_id=contact_id)


def _contact_or_404(crm: Crm, contact_id: int) -> Contact:
    try:
        return crm.get_contact(contact_id)
    except ContactNotFoundError as error:
        raise Http404("No Contact has this id.") from error
