"""The LDAP sign-in page: the person gives their directory username and password.

The directory is an outgoing port. `configured_directory` builds the real adapter from the
settings, and tests replace it with a fake. An LDAP account must have two-step sign-in, so a
person without it goes straight to set it up, and `TwoStepMiddleware` keeps them there.
"""

from __future__ import annotations

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django_otp import user_has_device

from patron.core.external_identity import SignInRefusedError, sign_in_external
from patron.core.ldap_directory import LdapDirectory, configured_directory
from patron.core.two_step_pages import begin_code_step

# The directory already checked the password, so the session needs only a backend that loads
# the user by id on later requests.
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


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
    if user_has_device(user):
        return begin_code_step(request, user, MODEL_BACKEND, reverse("home"))
    login(request, user, backend=MODEL_BACKEND)
    return redirect("two_step")


def _render(request: HttpRequest, form: LdapSignInForm, status: int = 200) -> HttpResponse:
    context = {"form": form, "ldap_name": settings.LDAP.name}
    return render(request, "registration/ldap_sign_in.html", context, status=status)


def _directory() -> LdapDirectory:
    directory = configured_directory()
    if directory is None:
        raise Http404("LDAP sign-in is not set up.")
    return directory

