"""The page where an invitee accepts an invitation and creates a local account."""

from __future__ import annotations

from django.contrib.auth import login
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.core.invitations import InvitationNotFoundError, accept_invitation, open_invitation


def accept_invitation_page(request: HttpRequest, token: str) -> HttpResponse:
    """Let an invitee choose a password. A wrong, used, or expired link shows a 404 page."""
    try:
        return _accept_or_ask_for_password(request, token)
    except InvitationNotFoundError:
        return render(request, "core/invitation_not_found.html", status=404)


def _accept_or_ask_for_password(request: HttpRequest, token: str) -> HttpResponse:
    invitation = open_invitation(token)
    invitee = User(username=invitation.email, email=invitation.email)
    form = SetPasswordForm(invitee, request.POST or None)
    if not form.is_valid():
        return render(
            request, "core/accept_invitation.html", {"form": form, "email": invitee.email}
        )
    user = accept_invitation(token, form.cleaned_data["new_password1"])
    login(request, user)
    return redirect("home")
