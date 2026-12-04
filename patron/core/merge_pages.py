"""The page where staff find a duplicate of a Contact and merge it into that Contact."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.core.contact_merge import MergeFailedError
from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors


class MergeForm(forms.Form):
    absorbed_contact_id = forms.IntegerField(widget=forms.HiddenInput)


@login_required
def merge_contacts_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Find the duplicate, then merge it into this Contact, which is the one kept.

    A merge that a plugin's handler refused answers 409 Conflict and changes nothing.
    """
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    form = MergeForm(request.POST or None)
    status = 200
    try:
        kept = save_or_add_errors(
            form, lambda data: crm.merge_contacts(contact.id, data["absorbed_contact_id"])
        )
    except MergeFailedError as error:
        form.add_error(None, str(error))
        kept, status = None, 409
    if kept is not None:
        return redirect("contact", contact_id=kept.id)
    query = request.GET.get("q", "")
    others = [other for other in crm.search_contacts(query) if other.id != contact.id]
    context = {"contact": contact, "query": query, "others": others, "form": form}
    return render(request, "core/merge_form.html", context, status=status)
