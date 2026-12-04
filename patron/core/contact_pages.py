"""Server-rendered pages where staff create, view, and edit Contacts through `Crm`."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.core.crm import EDITABLE_CONTACT_FIELDS, Crm
from patron.core.models import Contact


class ContactForm(forms.ModelForm):
    """Renders and checks the Contact fields. `Crm` does the write, never `form.save()`."""

    class Meta:
        model = Contact
        fields = EDITABLE_CONTACT_FIELDS


@login_required
def search_page(request: HttpRequest) -> HttpResponse:
    query = request.GET.get("q", "")
    contacts = Crm(request.user).search_contacts(query)
    return render(request, "core/search.html", {"query": query, "contacts": contacts})


@login_required
def new_contact_page(request: HttpRequest) -> HttpResponse:
    form = ContactForm(request.POST or None)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form})
    contact = Crm(request.user).create_contact(form.cleaned_data)
    return redirect("contact", contact_id=contact.id)


class TagForm(forms.Form):
    name = forms.CharField(label="Tag", max_length=100)


@login_required
def contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    return render_contact_page(request, Crm(request.user), contact_id, tag_form=TagForm())


def render_contact_page(
    request: HttpRequest, crm: Crm, contact_id: int, tag_form: TagForm
) -> HttpResponse:
    """Show a Contact with its tags and Relationships, and a form to add a tag."""
    context = {
        "contact": crm.get_contact(contact_id),
        "tags": crm.contact_tags(contact_id),
        "relationships": crm.contact_relationships(contact_id),
        "tag_form": tag_form,
    }
    return render(request, "core/contact.html", context)


@login_required
def edit_contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    form = ContactForm(request.POST or None, instance=contact)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form, "contact": contact})
    changes = {name: form.cleaned_data[name] for name in form.changed_data}
    crm.update_contact(contact_id, changes)
    return redirect("contact", contact_id=contact_id)
