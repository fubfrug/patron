"""The LDAP sign-in page: the person gives their directory username and password.

The directory is an outgoing port. `configured_directory` builds the real adapter from the
settings, and tests replace it with a fake. An LDAP account must have two-step sign-in, so a
person without it goes straight to set it up, and `TwoStepMiddleware` keeps them there.
"""

from __future__ import annotations

from django import forms
from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from patron.core.external_identity import SignInRefusedError, sign_in_external
from patron.core.ldap_directory import LdapDirectory, configured_directory
from patron.core.two_step_pages import finish_directory_sign_in


class LdapSignInForm(forms.Form):
    username = forms.CharField(max_length=256, widget=forms.TextInput(attrs={"autofocus": True}))
    password = forms.CharField(max_length=1024, strip=False, widget=forms.PasswordInput)


def sign_in_page(request: HttpRequest) -> HttpResponse:
    """Sign the person in, or show the form again with why not."""
    directory = _directory()
    form = LdapSignInForm(request.POST or None)
    if not form.is_valid():
        return _render(request, form)
    try:
        identity = directory.identity_for(
            form.cleaned_data["username"], form.cleaned_data["password"]
        )
        user = sign_in_external(identity)
    except SignInRefusedError as refusal:
        form.add_error(None, refusal.args[0])
        return _render(request, form, status=403)
    return finish_directory_sign_in(request, user, reverse("home"))


def _render(request: HttpRequest, form: LdapSignInForm, status: int = 200) -> HttpResponse:
    context = {"form": form, "ldap_name": settings.LDAP.name}
    return render(request, "registration/ldap_sign_in.html", context, status=status)


def _directory() -> LdapDirectory:
    directory = configured_directory()
    if directory is None:
        raise Http404("LDAP sign-in is not set up.")
    return directory
