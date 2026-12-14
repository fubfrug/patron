"""The Donations pages. Patron mounts them under `donations/`."""

from __future__ import annotations

from django.urls import path

from patron.donations.pages import record_donation_page

urlpatterns = [
    path("contacts/<int:contact_id>/new/", record_donation_page, name="record_donation"),
]
