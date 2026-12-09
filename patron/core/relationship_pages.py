"""Pages where staff add and remove a Contact's Relationships through `Crm`."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors
from patron.core.models import Relationship


class RelationshipForm(forms.Form):
    kind = forms.ChoiceField(choices=Relationship.Kind.choices)
    related_contact_id = forms.IntegerField(widget=forms.HiddenInput)


@login_required
def new_relationship_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Find the other Contact, then choose what it is to this one."""
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    form = RelationshipForm(request.POST or None)
    relationship = save_or_add_errors(form, lambda data: crm.add_relationship(contact_id, **data))
    if relationship is not None:
        return redirect("contact", contact_id=contact_id)
    query = request.GET.get("q", "")
    others = [other for other in crm.search_contacts(query) if other.id != contact_id]
    context = {"contact": contact, "query": query, "others": others, "form": form}
    return render(request, "core/relationship_form.html", context)


@require_POST
@login_required
def remove_relationship_page(
    request: HttpRequest, contact_id: int, relationship_id: int
) -> HttpResponse:
    Crm(request.user).remove_relationship(contact_id, relationship_id)
    return redirect("contact", contact_id=contact_id)
