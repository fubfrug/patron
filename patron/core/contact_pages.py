"""Server-rendered pages where staff find, create, view, edit, and tag Contacts through `Crm`."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.contact_search import SEARCH_RESULT_LIMIT
from patron.core.crm import EDITABLE_CONTACT_FIELDS, Crm
from patron.core.form_saving import save_or_add_errors
from patron.core.models import Contact, Tag


class ContactForm(forms.ModelForm):
    """Renders and checks the Contact fields. `Crm` does the write, never `form.save()`."""

    class Meta:
        model = Contact
        fields = EDITABLE_CONTACT_FIELDS


class TagForm(forms.Form):
    name = forms.CharField(label="Tag", max_length=Tag._meta.get_field("name").max_length)


@login_required
def search_page(request: HttpRequest) -> HttpResponse:
    query = request.GET.get("q", "")
    contacts = Crm(request.user).search_contacts(query)
    context = {
        "query": query,
        "contacts": contacts,
        "more_not_shown": len(contacts) == SEARCH_RESULT_LIMIT,
    }
    return render(request, "core/search.html", context)


@login_required
def new_contact_page(request: HttpRequest) -> HttpResponse:
    form = ContactForm(request.POST or None)
    if not form.is_valid():
        return render(request, "core/contact_form.html", {"form": form})
    contact = Crm(request.user).create_contact(form.cleaned_data)
    return redirect("contact", contact_id=contact.id)


@login_required
def contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    return _render_contact_page(request, Crm(request.user), contact_id, TagForm())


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


@require_POST
@login_required
def add_tag_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Tag the Contact. A refused tag shows the Contact page again with the reason."""
    crm = Crm(request.user)
    form = TagForm(request.POST)
    tag = save_or_add_errors(form, lambda data: crm.add_tag(contact_id, **data))
    if tag is None:
        return _render_contact_page(request, crm, contact_id, form)
    return redirect("contact", contact_id=contact_id)


@require_POST
@login_required
def remove_tag_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    Crm(request.user).remove_tag(contact_id, request.POST.get("name", ""))
    return redirect("contact", contact_id=contact_id)


def _render_contact_page(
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
