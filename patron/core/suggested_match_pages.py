"""The page where staff confirm or reject the Suggested matches that matching left for them."""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.contact_merge import MergeFailedError
from patron.core.crm import Crm


class DecisionForm(forms.Form):
    # The page draws its own two buttons, so these choices need no labels.
    decision = forms.ChoiceField(choices=[("confirm", "confirm"), ("reject", "reject")])


@login_required
def suggested_matches_page(request: HttpRequest) -> HttpResponse:
    return _render_matches(request, Crm(request.user))


@require_POST
@login_required
def resolve_suggested_match_page(request: HttpRequest, match_id: int) -> HttpResponse:
    """Confirm or reject one Suggested match. A merge a plugin refused answers 409 Conflict."""
    crm = Crm(request.user)
    form = DecisionForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Choose to confirm or reject the Suggested match.")
    try:
        crm.resolve_suggested_match(match_id, confirm=form.cleaned_data["decision"] == "confirm")
    except MergeFailedError as error:
        return _render_matches(request, crm, error=str(error), status=409)
    return redirect("suggested_matches")


def _render_matches(
    request: HttpRequest, crm: Crm, *, error: str = "", status: int = 200
) -> HttpResponse:
    context = {"matches": crm.suggested_matches(), "error": error}
    return render(request, "core/suggested_matches.html", context, status=status)
