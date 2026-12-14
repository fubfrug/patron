"""The Donations pages and the Donations panel. Every read and write goes through a Command."""

from __future__ import annotations

from collections.abc import Mapping

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from patron.donations.commands import (
    DONATION_READ,
    DONATION_WRITE,
    ContactDonations,
    IsCorporateOrLaborDonor,
    MarkCorporateOrLaborDonor,
    RecordDonation,
)
from patron.donations.corporate_or_labor_donors import may_be_marked
from patron.donations.models import Donation
from patron.plugin_contract import ContactRecord, Crm, Panel, save_or_add_errors

# How many of the newest Donations the panel lists.
PANEL_DONATION_COUNT = 3


class DonationForm(forms.Form):
    """The record-a-Donation form. `RecordDonation` checks the values that go together."""

    date_accepted = forms.DateField(
        label="Date accepted", widget=forms.DateInput(attrs={"type": "date"})
    )
    amount = forms.DecimalField(
        label="Amount in dollars",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
    )
    payment_method = forms.ChoiceField(
        label="Payment method", choices=Donation.PaymentMethod.choices, widget=forms.RadioSelect
    )
    check_number = forms.CharField(
        label="Check number",
        required=False,
        help_text="For a check only.",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )


@login_required
def record_donation_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Record a check or cash Donation for the Contact, then show the Contact."""
    crm = Crm(request.user)
    crm.require(DONATION_WRITE)
    donor = crm.get_contact(contact_id)
    form = DonationForm(request.POST or None)
    recorded = save_or_add_errors(
        form, lambda data: crm.perform(RecordDonation(donor_id=donor.id, **data))
    )
    if recorded is None:
        return render(request, "donations/record_donation.html", {"form": form, "donor": donor})
    return redirect("contact", contact_id=donor.id)


@require_POST
@login_required
def mark_corporate_or_labor_donor_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Mark the Contact as a Corporate or labor Donor, or unmark it, then show the Contact.

    A refused mark, such as from a page shown before the Contact became a person, shows why.
    """
    marked = request.POST.get("marked") == "true"
    try:
        Crm(request.user).perform(MarkCorporateOrLaborDonor(contact_id, marked=marked))
    except ValidationError as error:
        context = {"contact_id": contact_id, "reason": " ".join(error.messages)}
        return render(request, "donations/mark_refused.html", context, status=409)
    return redirect("contact", contact_id=contact_id)


def _panel_values(crm: Crm, record: ContactRecord) -> Mapping[str, object]:
    """The Donations panel's values: the newest Donations, the Corporate or labor mark, and
    where to record a Donation or change the mark."""
    donations = crm.perform(ContactDonations(record.id))
    can_write = DONATION_WRITE in crm.permissions()
    is_marked = crm.perform(IsCorporateOrLaborDonor(record.id))
    # A marked Contact can always be unmarked, even after it stopped being an organization.
    can_change_mark = can_write and (is_marked or may_be_marked(record.fields))
    mark_url = reverse("donations:mark_corporate_or_labor_donor", args=[record.id])
    return {
        "donations": donations[:PANEL_DONATION_COUNT],
        "count": len(donations),
        "record_url": reverse("donations:record_donation", args=[record.id]) if can_write else "",
        "is_corporate_or_labor": is_marked,
        "mark_url": mark_url if can_change_mark else "",
    }


DONATIONS_PANEL = Panel(
    "donations:donations",
    "Donations",
    "donations/donations_panel.html",
    DONATION_READ,
    _panel_values,
)
