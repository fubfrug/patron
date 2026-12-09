"""Sign-in with optional two-step, and the page where a user turns on two-step sign-in.

A user with a confirmed TOTP device signs in in two steps. The password step only records,
in the session, who passed it. The user is not signed in until the code step succeeds.
`django-otp` checks each code: it refuses a code that was already used and slows down
repeated wrong guesses.
"""

from __future__ import annotations

from base64 import b32encode

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.crypto import constant_time_compare
from django_otp import login as mark_session_verified
from django_otp import user_has_device
from django_otp.plugins.otp_totp.models import TOTPDevice

from patron.core.crm import Crm

# The session key that holds who passed the first step (password or OIDC) and where they were
# going.
FIRST_STEP_KEY = "patron_two_step_password_passed"

WRONG_CODE = "That code is not right. Enter the current code from your authenticator app."
TOO_MANY_WRONG_CODES = "Too many wrong codes. Wait a minute, then enter the current code."

# A directory such as OIDC or LDAP already checked who the person is, so the session needs only
# a backend that loads the user by id on later requests.
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


class CodeForm(forms.Form):
    code = forms.CharField(
        label="Code from your authenticator app",
        max_length=6,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )


def confirmed_device(user: User) -> TOTPDevice | None:
    return TOTPDevice.objects.devices_for_user(user, confirmed=True).first()


class SignInView(LoginView):
    """The password step. A user with two-step sign-in goes on to the code step.

    When OIDC or LDAP is set up, the page also offers to sign in with the provider or directory.
    """

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        return {
            **super().get_context_data(**kwargs),
            "oidc_name": settings.OIDC.name if settings.OIDC else None,
            "ldap_name": settings.LDAP.name if settings.LDAP else None,
        }

    def form_valid(self, form: AuthenticationForm) -> HttpResponse:
        user = form.get_user()
        if not user_has_device(user):
            return super().form_valid(form)
        return begin_code_step(self.request, user, user.backend, self.get_success_url())


def begin_code_step(request: HttpRequest, user: User, backend: str, next_url: str) -> HttpResponse:
    """Record that the user passed the first step of sign-in, and send them to the code step.

    The first step is the password or a directory sign-in such as OIDC.
    """
    request.session[FIRST_STEP_KEY] = {
        "user_id": user.pk,
        "session_auth_hash": user.get_session_auth_hash(),
        "backend": backend,
        "next": next_url,
    }
    return redirect("sign_in_code")


def finish_directory_sign_in(request: HttpRequest, user: User, next_url: str) -> HttpResponse:
    """Sign in a user a directory vouched for, after the code step if they have two-step on."""
    if user_has_device(user):
        return begin_code_step(request, user, MODEL_BACKEND, next_url)
    login(request, user, backend=MODEL_BACKEND)
    return redirect(next_url)


def sign_in_code_page(request: HttpRequest) -> HttpResponse:
    """The code step. Without a passed password step, it sends the user back to sign in."""
    passed = request.session.pop(FIRST_STEP_KEY, None)
    device = _password_step_device(passed)
    if device is None:
        return redirect("login")
    form = CodeForm(request.POST or None)
    device = verify_code(form, device)
    if device is None:
        request.session[FIRST_STEP_KEY] = passed
        return render(request, "registration/sign_in_code.html", {"form": form})
    login(request, device.user, backend=passed["backend"])
    mark_session_verified(request, device)
    return redirect(passed["next"])


def _password_step_device(passed: dict[str, object] | None) -> TOTPDevice | None:
    """Return the device of the active user who passed the password step, if there is one.

    A password change since the password step cancels it, as it ends the user's sessions.
    """
    if passed is None:
        return None
    user = User.objects.filter(pk=passed["user_id"], is_active=True).first()
    if user is None:
        return None
    if not constant_time_compare(passed["session_auth_hash"], user.get_session_auth_hash()):
        return None
    return confirmed_device(user)


@login_required
def two_step_page(request: HttpRequest) -> HttpResponse:
    """Show whether two-step sign-in is on. If it is off, let the user turn it on."""
    if user_has_device(request.user):
        return render(request, "registration/two_step.html", {"is_on": True})
    unconfirmed = _unconfirmed_device(request.user)
    form = CodeForm(request.POST or None)
    device = verify_code(form, unconfirmed)
    if device is None:
        device = unconfirmed
        context = {
            "form": form,
            "key": b32encode(device.bin_key).decode(),
            "config_url": device.config_url,
            "required": Crm(request.user).two_step_required(),
        }
        return render(request, "registration/two_step.html", context)
    device.confirmed = True
    device.save(update_fields=["confirmed"])
    mark_session_verified(request, device)
    return redirect("two_step")


def _unconfirmed_device(user: User) -> TOTPDevice:
    """Return the device the user is setting up, with a new key if they have none yet."""
    device = TOTPDevice.objects.devices_for_user(user, confirmed=False).first()
    if device is not None:
        return device
    return TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=False)


def verify_code(form: CodeForm, device: TOTPDevice) -> TOTPDevice | None:
    """Check a submitted code and return the device, fresh from the database, if it is right.

    The check locks the device row, so overlapping requests can't both use one code or lose
    each other's count of wrong codes. A wrong code, or one sent too soon after wrong ones,
    adds an error to the form.
    """
    if not form.is_valid():
        return None
    with transaction.atomic():
        locked = TOTPDevice.objects.select_for_update().get(pk=device.pk)
        allowed, _ = locked.verify_is_allowed()
        if not allowed:
            form.add_error("code", TOO_MANY_WRONG_CODES)
            return None
        if locked.verify_token(form.cleaned_data["code"]):
            return locked
    form.add_error("code", WRONG_CODE)
    return None
