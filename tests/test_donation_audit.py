"""The audit triggers record every Donation write, and a Contact's history shows those rows
only to readers who may read Donations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command

from patron.core.crm import Crm
from patron.core.plugin_audit import missing_audit_triggers
from patron.donations.commands import RecordDonation
from patron.donations.refunds_and_voids import RecordRefund, VoidDonation


def _record(crm: Crm, donor_id: int) -> None:
    crm.perform(RecordDonation(donor_id, date(2026, 3, 2), Decimal("100"), "check", "1042"))


def _donation_entries(reader: Crm, contact_id: int) -> list[tuple[str, str]]:
    return [
        (entry.event_type, entry.actor)
        for entry in reader.contact_history(contact_id)
        if entry.event_type.startswith("donation.")
    ]


def test_recording_a_donation_is_audited_with_who_recorded_it(
    clerk_crm: Crm, clerk_user: User
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})

    _record(clerk_crm, donor.id)

    assert _donation_entries(clerk_crm, donor.id) == [("donation.created", f"user:{clerk_user.pk}")]


def test_a_comptroller_sees_donation_audit_rows(clerk_crm: Crm, comptroller_crm: Crm) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})

    _record(clerk_crm, donor.id)

    assert [event for event, _ in _donation_entries(comptroller_crm, donor.id)] == [
        "donation.created"
    ]


def test_a_reader_who_may_not_read_donations_sees_no_donation_audit_rows(
    crm: Crm, clerk_crm: Crm
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})

    _record(clerk_crm, donor.id)

    assert crm.can_read_sensitive()
    assert _donation_entries(crm, donor.id) == []
    assert [entry.event_type for entry in crm.contact_history(donor.id)] == ["contact.created"]


def test_every_audited_plugin_table_has_its_trigger(db: None) -> None:
    assert missing_audit_triggers() == []


def test_migrate_refuses_to_finish_when_an_audited_table_has_no_trigger(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The widgets test plugin attaches no trigger, so listing its model makes one missing.
    widgets_app = apps.get_app_config("widgets")
    monkeypatch.setattr(
        widgets_app, "audited_models", {"Widget": "widgets:widget.read"}, raising=False
    )

    with pytest.raises(CommandError, match="widgets"):
        call_command("migrate", verbosity=0)


def test_an_audited_model_whose_table_does_not_exist_yet_needs_no_trigger(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Before a plugin's first migration, or after it is migrated to zero, its table is absent.
    widgets_app = apps.get_app_config("widgets")
    monkeypatch.setattr(
        widgets_app, "audited_models", {"Widget": "widgets:widget.read"}, raising=False
    )
    monkeypatch.setattr(widgets_app.get_model("Widget")._meta, "db_table", "no_such_table")

    assert missing_audit_triggers() == []


def test_donations_migrate_to_zero_and_back_without_an_error(db: None) -> None:
    call_command("migrate", "donations", "zero", verbosity=0)
    call_command("migrate", "donations", verbosity=0)

    assert missing_audit_triggers() == []


def test_a_refund_and_a_void_are_audited(
    clerk_crm: Crm, comptroller_crm: Crm, comptroller_user: User
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})
    check = clerk_crm.perform(
        RecordDonation(donor.id, date(2026, 3, 2), Decimal("100"), "check", "1042")
    )
    refund = clerk_crm.perform(RecordRefund(check.id, date(2026, 4, 1), Decimal("10")))

    comptroller_crm.perform(VoidDonation(refund.id, "Wrong amount."))

    entries = _donation_entries(clerk_crm, donor.id)
    assert [event for event, _ in entries] == [
        "donation.created",
        "donation.created",
        "donation.updated",
    ]
    assert entries[-1] == ("donation.updated", f"user:{comptroller_user.pk}")
