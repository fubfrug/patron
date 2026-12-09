"""The page where staff confirm a request to be forgotten and erase a Contact."""

from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.core.contact_erasure import EraseFailedError
from patron.core.crm import Crm
from patron.core.permissions import CONTACT_ERASE


@login_required
def erase_contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Ask to confirm the erasure, then erase the Contact.

    An erasure that a plugin refused answers 409 Conflict and changes nothing.
    """
    crm = Crm(request.user)
    crm.require(CONTACT_ERASE)
    contact = crm.get_contact(contact_id)
    if request.method != "POST":
        return render(request, "core/erase_form.html", {"contact": contact})
    try:
        crm.erase_contact(contact.id)
    except EraseFailedError as error:
        context = {"contact": contact, "error": str(error)}
        return render(request, "core/erase_form.html", context, status=409)
    return redirect("contact", contact_id=contact.id)
