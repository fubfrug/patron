"""The Donation page, and the pages that record a refund or chargeback and void an entry.

Every read and write goes through a Command. A void has its own page, because a destructive
action asks for confirmation on its own page (docs/design/design-language.md).
"""

from __future__ import annotations

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from patron.donations.commands import (
    DONATION_WRITE,
    ContactDonations,
    DonationRecord,
    GetDonation,
)
from patron.donations.models import Donation
from patron.donations.refunds_and_voids import DONATION_VOID, RecordRefund, VoidDonation
from patron.plugin_contract import Crm, save_or_add_errors


class RefundForm(forms.Form):
    """The record-a-refund form. `RecordRefund` checks the amount against the original."""

    kind = forms.ChoiceField(
        label="Kind",
        choices=[
            (Donation.Kind.REFUND, "Refund: the organization gave the money back"),
            (Donation.Kind.CHARGEBACK, "Chargeback: the Donor's bank took the money back"),
        ],
        initial=Donation.Kind.REFUND,
        widget=forms.RadioSelect,
    )
    refunded_on = forms.DateField(
        label="Date refunded", widget=forms.DateInput(attrs={"type": "date"})
    )
    amount = forms.DecimalField(
        label="Amount in dollars",
        help_text="How much went back, such as 25.00.",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
    )


class VoidForm(forms.Form):
    reason = forms.CharField(
        label="Reason for the void",
        help_text="Such as: Entered twice, or the check bounced.",
        error_messages={"required": "Enter the reason for the void."},
        widget=forms.Textarea(attrs={"rows": 3}),
    )


@login_required
def donation_page(request: HttpRequest, donation_id: int) -> HttpResponse:
    """Show one Donation, refund, or chargeback, with the refunds of a Donation."""
    crm = Crm(request.user)
    entry = crm.perform(GetDonation(donation_id))
    permissions = crm.permissions()
    refunds = [
        refund
        for refund in crm.perform(ContactDonations(entry.donor_id))
        if refund.refund_of_id == entry.id
    ]
    can_refund = entry.refund_of_id is None and not entry.voided
    context = {
        "entry": entry,
        "donor": crm.get_contact(entry.donor_id),
        "refunds": refunds,
        "can_refund": can_refund and DONATION_WRITE in permissions,
        "can_void": not entry.voided and DONATION_VOID in permissions,
    }
    return render(request, "donations/donation.html", context)


@login_required
def record_refund_page(request: HttpRequest, donation_id: int) -> HttpResponse:
    """Record a refund or chargeback of the Donation, then show the Donation."""
    crm = Crm(request.user)
    crm.require(DONATION_WRITE)
    entry = crm.perform(GetDonation(donation_id))
    form = RefundForm(request.POST or None)
    recorded = save_or_add_errors(
        form, lambda data: crm.perform(RecordRefund(donation_id=entry.id, **data))
    )
    if recorded is None:
        return _render_action(request, "donations/record_refund.html", form, crm, entry)
    return redirect("donations:donation", donation_id=entry.id)


@login_required
def void_donation_page(request: HttpRequest, donation_id: int) -> HttpResponse:
    """Void the entry with a reason, then show it."""
    crm = Crm(request.user)
    crm.require(DONATION_VOID)
    entry = crm.perform(GetDonation(donation_id))
    form = VoidForm(request.POST or None)
    voided = save_or_add_errors(
        form, lambda data: crm.perform(VoidDonation(donation_id=entry.id, **data))
    )
    if voided is None:
        return _render_action(request, "donations/void_donation.html", form, crm, entry)
    return redirect("donations:donation", donation_id=entry.id)


def _render_action(
    request: HttpRequest, template: str, form: forms.Form, crm: Crm, entry: DonationRecord
) -> HttpResponse:
    context = {"form": form, "entry": entry, "donor": crm.get_contact(entry.donor_id)}
    return render(request, template, context)
