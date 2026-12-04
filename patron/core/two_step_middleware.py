"""Middleware that keeps a signed-in user from pages until their two-step sign-in is in order.

It runs after `django-otp`'s `OTPMiddleware`, which marks a session as verified once the user
enters a code. For a signed-in user whose session is not verified:

- If the user has two-step sign-in, the session never passed the code step, so it signs the
  user out. This covers sessions that began before the user turned two-step sign-in on.
- If the user must have two-step sign-in, because they have an LDAP account or a Role they
  hold requires it, it sends them to set it up first.
"""

from __future__ import annotations

from collections.abc import Callable

from django.contrib.auth import logout
from django.contrib.auth.views import LogoutView, redirect_to_login
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django_otp import user_has_device

from patron.core.crm import Crm
from patron.core.two_step_pages import SignInView, sign_in_code_page, two_step_page

# The pages a user can reach while their two-step sign-in is not in order.
OPEN_VIEWS = {two_step_page, sign_in_code_page}
OPEN_VIEW_CLASSES = {SignInView, LogoutView}


class TwoStepMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        return self.get_response(request)

    def process_view(
        self, request: HttpRequest, view: Callable[..., HttpResponse], *args: object
    ) -> HttpResponse | None:
        user = request.user
        if not user.is_authenticated or user.is_verified() or _is_open(view):
            return None
        if user_has_device(user):
            logout(request)
            return redirect_to_login(request.get_full_path())
        if Crm(user).two_step_required():
            return redirect("two_step")
        return None


def _is_open(view: Callable[..., HttpResponse]) -> bool:
    return view in OPEN_VIEWS or getattr(view, "view_class", None) in OPEN_VIEW_CLASSES
