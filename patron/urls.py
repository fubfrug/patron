"""URL routes for Patron."""

from __future__ import annotations

from django.urls import path

from patron.home_page import home_page

urlpatterns = [
    path("", home_page, name="home"),
]
