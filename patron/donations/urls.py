"""The Donations pages. Patron mounts them under `donations/`."""

from __future__ import annotations

from django.urls import path

from patron.donations.pages import mark_corporate_or_labor_donor_page, record_donation_page
from patron.donations.refund_and_void_pages import (
    donation_page,
    record_refund_page,
    void_donation_page,
)

urlpatterns = [
    path("contacts/<int:contact_id>/new/", record_donation_page, name="record_donation"),
    path(
        "contacts/<int:contact_id>/corporate-or-labor/",
        mark_corporate_or_labor_donor_page,
        name="mark_corporate_or_labor_donor",
    ),
    path("<int:donation_id>/", donation_page, name="donation"),
    path("<int:donation_id>/refund/", record_refund_page, name="record_refund"),
    path("<int:donation_id>/void/", void_donation_page, name="void_donation"),
]
