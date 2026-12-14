"""The Donations pages. Patron mounts them under `donations/`."""

from __future__ import annotations

from django.urls import path

from patron.donations.deposit_batch_pages import (
    add_to_deposit_batch_page,
    deposit_batch_page,
    deposit_batches_page,
    remove_from_deposit_batch_page,
)
from patron.donations.pages import (
    contact_donations_page,
    joint_check_page,
    mark_corporate_or_labor_donor_page,
    record_donation_page,
)
from patron.donations.refund_and_void_pages import (
    donation_page,
    record_refund_page,
    void_donation_page,
)

urlpatterns = [
    path("contacts/<int:contact_id>/", contact_donations_page, name="contact_donations"),
    path("contacts/<int:contact_id>/new/", record_donation_page, name="record_donation"),
    path("contacts/<int:contact_id>/joint-check/", joint_check_page, name="joint_check"),
    path(
        "contacts/<int:contact_id>/corporate-or-labor/",
        mark_corporate_or_labor_donor_page,
        name="mark_corporate_or_labor_donor",
    ),
    path("deposit-batches/", deposit_batches_page, name="deposit_batches"),
    path("deposit-batches/<int:batch_id>/", deposit_batch_page, name="deposit_batch"),
    path(
        "deposit-batches/<int:batch_id>/add/",
        add_to_deposit_batch_page,
        name="add_to_deposit_batch",
    ),
    path(
        "deposit-batches/<int:batch_id>/remove/<int:donation_id>/",
        remove_from_deposit_batch_page,
        name="remove_from_deposit_batch",
    ),
    path("<int:donation_id>/", donation_page, name="donation"),
    path("<int:donation_id>/refund/", record_refund_page, name="record_refund"),
    path("<int:donation_id>/void/", void_donation_page, name="void_donation"),
]
