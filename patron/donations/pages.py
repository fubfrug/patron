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
    DonationRecord,
    IsCorporateOrLaborDonor,
    MarkCorporateOrLaborDonor,
    RecordDonation,
    RecordJointCheck,
)
from patron.donations.corporate_or_labor_donors import may_be_marked
from patron.donations.models import Donation
from patron.plugin_contract import ContactRecord, Crm, Panel, save_or_add_errors

# How many of the newest Donations the panel lists.
PANEL_DONATION_COUNT = 3

# The form attributes of a money field, shared by every Donations form.
AMOUNT_ATTRS = {"inputmode": "decimal", "autocomplete": "off"}
_CHECK_NUMBER_ATTRS = {"inputmode": "numeric", "autocomplete": "off"}


class DonationForm(forms.Form):
    """The record-a-Donation form. `RecordDonation` checks the values that go together."""

    date_accepted = forms.DateField(
        label="Date accepted", widget=forms.DateInput(attrs={"type": "date"})
    )
    amount = forms.DecimalField(label="Amount in dollars", widget=forms.TextInput(AMOUNT_ATTRS))
    payment_method = forms.ChoiceField(
        label="Payment method", choices=Donation.PaymentMethod.choices, widget=forms.RadioSelect
    )
    check_number = forms.CharField(
        label="Check number",
        required=False,
        help_text="For a check only.",
        widget=forms.TextInput(_CHECK_NUMBER_ATTRS),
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


@login_required
def contact_donations_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """List every Donation, refund, and chargeback of the Contact, each linked to its page."""
    crm = Crm(request.user)
    donations = crm.perform(ContactDonations(contact_id))
    context = {"donor": crm.get_contact(contact_id), "donations": donations}
    return render(request, "donations/contact_donations.html", context)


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


class JointCheckForm(forms.Form):
    """Record a joint check, split between the Contact and a related Contact, or under one.

    `RecordJointCheck` checks that a split adds up to the check.
    """

    SPLIT = "split"
    ONE_DONOR = "one"

    date_accepted = forms.DateField(
        label="Date accepted", widget=forms.DateInput(attrs={"type": "date"})
    )
    check_number = forms.CharField(
        label="Check number",
        widget=forms.TextInput(_CHECK_NUMBER_ATTRS),
    )
    amount = forms.DecimalField(
        label="Check amount in dollars", widget=forms.TextInput(AMOUNT_ATTRS)
    )
    handling = forms.ChoiceField(label="How to record it", widget=forms.RadioSelect)
    second_donor = forms.TypedChoiceField(
        label="Other Donor", coerce=int, required=False, empty_value=None
    )
    first_amount = forms.DecimalField(required=False, widget=forms.TextInput(AMOUNT_ATTRS))
    second_amount = forms.DecimalField(
        label="Other Donor's share in dollars",
        required=False,
        widget=forms.TextInput(AMOUNT_ATTRS),
    )

    def __init__(
        self,
        *args: object,
        donor: ContactRecord,
        related: list[tuple[int, str]],
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.fields["handling"].choices = [
            (self.SPLIT, "Split it between two Donors"),
            (self.ONE_DONOR, f"Record it all under {donor.heading}"),
        ]
        self.fields["second_donor"].choices = [
            ("", "Choose the other Donor"),
            *related,
        ]
        self.fields["first_amount"].label = f"{donor.heading}'s share in dollars"

    def clean(self) -> dict[str, object]:
        data = super().clean()
        if data.get("handling") != self.SPLIT:
            return data
        if data.get("second_donor") is None:
            self.add_error("second_donor", "Choose the other Donor.")
        for share in ("first_amount", "second_amount"):
            if data.get(share) is None and share not in self.errors:
                self.add_error(share, "Enter each Donor's amount.")
        return data


@login_required
def joint_check_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Record a joint check from the Contact and another Donor, then show the Contact."""
    crm = Crm(request.user)
    crm.require(DONATION_WRITE)
    donor = crm.get_contact(contact_id)
    related = _related(crm, donor)
    form = JointCheckForm(request.POST or None, donor=donor, related=related)
    recorded = save_or_add_errors(form, lambda data: _record_joint_check(crm, donor, data))
    if recorded is None:
        context = {"form": form, "donor": donor, "has_related": bool(related)}
        return render(request, "donations/joint_check.html", context)
    return redirect("contact", contact_id=donor.id)


def _record_joint_check(
    crm: Crm, donor: ContactRecord, data: Mapping[str, object]
) -> list[DonationRecord]:
    if data["handling"] == JointCheckForm.ONE_DONOR:
        return [
            crm.perform(
                RecordDonation(
                    donor.id,
                    data["date_accepted"],
                    data["amount"],
                    Donation.PaymentMethod.CHECK,
                    data["check_number"],
                )
            )
        ]
    return crm.perform(
        RecordJointCheck(
            date_accepted=data["date_accepted"],
            check_number=data["check_number"],
            check_amount=data["amount"],
            first_donor_id=donor.id,
            first_amount=data["first_amount"],
            second_donor_id=data["second_donor"],
            second_amount=data["second_amount"],
        )
    )


def _related(crm: Crm, donor: ContactRecord) -> list[tuple[int, str]]:
    """The Contacts related to the Donor, each once, as choices such as "Bob Smith (Spouse)"."""
    choices: dict[int, str] = {}
    for link in crm.contact_relationships(donor.id):
        choices.setdefault(link.contact.id, f"{link.contact.heading} ({link.label})")
    return list(choices.items())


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
        "all_url": reverse("donations:contact_donations", args=[record.id]),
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
