"""The Deposit batch pages: create a batch, add Donations to it, and read its total.

Every read and write goes through a Command. Readers of Donations see the batches and their
totals. Only those who may record Donations see the forms that change them.
"""

from __future__ import annotations

from collections.abc import Iterable

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from patron.donations.commands import DONATION_READ, DONATION_WRITE, DonationRecord
from patron.donations.deposit_batch_commands import (
    AddToDepositBatch,
    CreateDepositBatch,
    DepositBatchDetails,
    DepositBatchDonations,
    DepositBatches,
    DepositBatchRecord,
    RemoveFromDepositBatch,
    UnbatchedDonations,
)
from patron.plugin_contract import Crm, save_or_add_errors


class DepositBatchForm(forms.Form):
    deposit_date = forms.DateField(
        label="Deposit date",
        help_text="The day the deposit went to the bank.",
        widget=forms.DateInput(attrs={"type": "date"}),
    )


class AddDonationsForm(forms.Form):
    """Choose Donations to add, from those in no batch that were accepted by the deposit."""

    donations = forms.TypedMultipleChoiceField(
        label="Donations in no Deposit batch",
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        error_messages={
            "required": "Choose at least one Donation to add.",
            "invalid_choice": "A chosen Donation can no longer be added. Choose again.",
        },
    )

    def __init__(self, *args: object, choices: list[tuple[int, str]], **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["donations"].choices = choices


@login_required
def deposit_batches_page(request: HttpRequest) -> HttpResponse:
    """List the Deposit batches with their totals, and start a new batch."""
    crm = Crm(request.user)
    crm.require(DONATION_READ)
    if request.method == "POST":
        crm.require(DONATION_WRITE)
    form = DepositBatchForm(request.POST or None)
    created = save_or_add_errors(form, lambda data: crm.perform(CreateDepositBatch(**data)))
    if created is not None:
        return redirect("donations:deposit_batch", batch_id=created.id)
    context = {
        "batches": crm.perform(DepositBatches()),
        "form": form if DONATION_WRITE in crm.permissions() else None,
    }
    return render(request, "donations/deposit_batches.html", context)


@login_required
def deposit_batch_page(request: HttpRequest, batch_id: int) -> HttpResponse:
    """Show a Deposit batch: its total, its Donations, and the Donations that may join it."""
    crm = Crm(request.user)
    batch = crm.perform(DepositBatchDetails(batch_id))
    return _render_batch(request, crm, batch, add_form=None)


@login_required
@require_POST
def add_to_deposit_batch_page(request: HttpRequest, batch_id: int) -> HttpResponse:
    crm = Crm(request.user)
    crm.require(DONATION_WRITE)
    batch = crm.perform(DepositBatchDetails(batch_id))
    form = _add_form(crm, batch, request.POST)
    added = save_or_add_errors(
        form,
        lambda data: crm.perform(AddToDepositBatch(batch_id, tuple(data["donations"]))),
    )
    if added is None:
        return _render_batch(request, crm, batch, add_form=form)
    return redirect("donations:deposit_batch", batch_id=batch_id)


@login_required
@require_POST
def remove_from_deposit_batch_page(
    request: HttpRequest, batch_id: int, donation_id: int
) -> HttpResponse:
    crm = Crm(request.user)
    crm.perform(RemoveFromDepositBatch(batch_id, donation_id))
    return redirect("donations:deposit_batch", batch_id=batch_id)


def _render_batch(
    request: HttpRequest,
    crm: Crm,
    batch: DepositBatchRecord,
    add_form: AddDonationsForm | None,
) -> HttpResponse:
    """Draw the batch page. `add_form` is a submitted form to show again with its errors."""
    can_change = DONATION_WRITE in crm.permissions()
    if can_change and add_form is None:
        add_form = _add_form(crm, batch, None)
    context = {
        "batch": batch,
        "rows": _with_donor_names(crm, crm.perform(DepositBatchDonations(batch.id))),
        "can_change": can_change,
        "add_form": add_form,
    }
    return render(request, "donations/deposit_batch.html", context)


def _add_form(crm: Crm, batch: DepositBatchRecord, data: object) -> AddDonationsForm:
    waiting = crm.perform(UnbatchedDonations(accepted_by=batch.deposit_date))
    choices = [
        (donation.id, _choice_label(donation, donor))
        for donation, donor in _with_donor_names(crm, waiting)
    ]
    return AddDonationsForm(data, choices=choices)


def _choice_label(donation: DonationRecord, donor: str) -> str:
    """A Donation as a checkbox label, such as "Mar 2, 2026 · Jane Smith · $250.00 · Cash"."""
    accepted = date_format(donation.date_accepted, "M j, Y")
    return f"{accepted} · {donor} · {donation.amount_shown} · {donation.payment_shown}"


def _with_donor_names(
    crm: Crm, donations: Iterable[DonationRecord]
) -> list[tuple[DonationRecord, str]]:
    """Pair each Donation with its Donor's name, looking up each Donor once."""
    names: dict[int, str] = {}
    rows = []
    for donation in donations:
        if donation.donor_id not in names:
            names[donation.donor_id] = crm.get_contact(donation.donor_id).heading
        rows.append((donation, names[donation.donor_id]))
    return rows
