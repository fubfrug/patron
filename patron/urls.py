"""URL routes for Patron."""

from __future__ import annotations

from django.contrib.auth.views import LoginView
from django.urls import path

from patron.core.contact_pages import contact_page, edit_contact_page, new_contact_page
from patron.home_page import home_page

urlpatterns = [
    path("", home_page, name="home"),
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("contacts/new/", new_contact_page, name="new_contact"),
    path("contacts/<int:contact_id>/", contact_page, name="contact"),
    path("contacts/<int:contact_id>/edit/", edit_contact_page, name="edit_contact"),
]
