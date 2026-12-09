"""The page where staff find a duplicate of a Contact and merge it into that Contact."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.core.contact_merge import MergeFailedError
from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm


class MergeForm(forms.Form):
    absorbed_contact_id = forms.IntegerField(widget=forms.HiddenInput)


@login_required
def merge_contacts_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Find the duplicate, then merge it into this Contact, which is the one kept.

    A merge that a plugin refused answers 409 Conflict and changes nothing.
    """
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    form = MergeForm(request.POST or None)
    if not form.is_valid():
        return _render_merge_form(request, crm, contact, form)
    try:
        crm.merge_contacts(contact.id, form.cleaned_data["absorbed_contact_id"])
    except ValidationError as error:
        form.add_error(None, error)
        return _render_merge_form(request, crm, contact, form)
    except MergeFailedError as error:
        form.add_error(None, str(error))
        return _render_merge_form(request, crm, contact, form, status=409)
    return redirect("contact", contact_id=contact.id)


def _render_merge_form(
    request: HttpRequest, crm: Crm, contact: ContactRecord, form: MergeForm, status: int = 200
) -> HttpResponse:
    query = request.GET.get("q", "")
    others = [other for other in crm.search_contacts(query) if other.id != contact.id]
    context = {"contact": contact, "query": query, "others": others, "form": form}
    return render(request, "core/merge_form.html", context, status=status)
