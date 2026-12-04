"""The two OIDC sign-in pages: one sends the person to the provider, one takes them back.

The provider is an outgoing port. `configured_provider` builds the real adapter from the
settings, and tests replace it with a fake.
"""

from __future__ import annotations

import base64
import hashlib
import secrets

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django_otp import user_has_device

from patron.core.external_identity import SignInRefusedError, sign_in_external
from patron.core.oidc_provider import OidcProvider, configured_provider
from patron.core.two_step_pages import begin_code_step

# The session key that holds one sign-in attempt between the two pages.
ATTEMPT_KEY = "patron_oidc_attempt"

# The provider already checked who the person is, so the session needs only a backend that
# loads the user by id on later requests.
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"

MFA_MISSING = (
    "Patron requires multi-factor authentication at your sign-in provider, and the provider"
    " did not report it. Sign in again with multi-factor authentication."
)


def start_page(request: HttpRequest) -> HttpResponse:
    provider = _provider()
    attempt = {
        "state": secrets.token_urlsafe(32),
        "nonce": secrets.token_urlsafe(32),
        "code_verifier": secrets.token_urlsafe(48),
    }
    request.session[ATTEMPT_KEY] = attempt
    url = provider.authorization_url(
        _callback_url(request),
        attempt["state"],
        attempt["nonce"],
        _code_challenge(attempt["code_verifier"]),
    )
    return redirect(url)


def callback_page(request: HttpRequest) -> HttpResponse:
    """Sign the person in, or show why not on a page of its own with status 403."""
    try:
        user = _signed_in_user(request)
    except SignInRefusedError as refusal:
        context = {"reason": refusal.args[0]}
        return render(request, "registration/sign_in_refused.html", context, status=403)
    if user_has_device(user):
        return begin_code_step(request, user, MODEL_BACKEND, reverse("home"))
    login(request, user, backend=MODEL_BACKEND)
    return redirect("home")


def _signed_in_user(request: HttpRequest) -> User:
    provider = _provider()
    attempt = request.session.pop(ATTEMPT_KEY, None)
    if attempt is None or request.GET.get("state") != attempt["state"]:
        raise SignInRefusedError("This sign-in expired or did not start here. Try again.")
    if "error" in request.GET:
        raise SignInRefusedError("The sign-in provider did not sign you in. Try again.")
    identity = provider.identity_for(
        request.GET.get("code", ""),
        _callback_url(request),
        attempt["nonce"],
        attempt["code_verifier"],
    )
    if settings.OIDC.require_mfa and not identity.mfa:
        raise SignInRefusedError(MFA_MISSING)
    return sign_in_external(identity)


def _provider() -> OidcProvider:
    provider = configured_provider()
    if provider is None:
        raise Http404("OIDC sign-in is not set up.")
    return provider


def _callback_url(request: HttpRequest) -> str:
    return request.build_absolute_uri(reverse("oidc_callback"))


def _code_challenge(code_verifier: str) -> str:
    """Return the PKCE S256 challenge for a verifier (RFC 7636)."""
    digest = hashlib.sha256(code_verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
