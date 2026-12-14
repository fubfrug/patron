"""Who may record and read Donations, through the Pipeline's Permission check."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

import pytest

from patron.core.commands import Command, UnregisteredCommandError, register_command
from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.donations.commands import ContactDonations, RecordDonation


def _check(donor_id: int) -> RecordDonation:
    return RecordDonation(donor_id, date(2026, 3, 2), Decimal("100"), "check", "1042")


def test_recording_a_donation_without_the_permission_fails(
    crm: Crm, clerk_crm: Crm, donations_installed: None
) -> None:
    donor = crm.create_contact({"kind": "person", "name": "Jane Smith"})

    with pytest.raises(PermissionDeniedError, match="donations:donation.write"):
        crm.perform(_check(donor.id))

    assert clerk_crm.perform(ContactDonations(donor.id)) == []


def test_reading_donations_without_the_permission_fails(
    crm: Crm, donations_installed: None
) -> None:
    donor = crm.create_contact({"kind": "person", "name": "Jane Smith"})

    with pytest.raises(PermissionDeniedError, match="donations:donation.read"):
        crm.perform(ContactDonations(donor.id))


def test_a_disabled_plugin_grants_nothing_and_its_donations_come_back_when_enabled(
    admin_crm: Crm, clerk_crm: Crm
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})
    recorded = clerk_crm.perform(_check(donor.id))

    admin_crm.disable_plugin("donations")
    with pytest.raises(PermissionDeniedError):
        clerk_crm.perform(_check(donor.id))
    with pytest.raises(PermissionDeniedError):
        clerk_crm.perform(ContactDonations(donor.id))

    admin_crm.enable_plugin("donations")
    assert clerk_crm.perform(ContactDonations(donor.id)) == [recorded]


def test_a_comptroller_reads_donations_but_cannot_record_them(
    clerk_crm: Crm, comptroller_crm: Crm
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})
    recorded = clerk_crm.perform(_check(donor.id))

    assert comptroller_crm.perform(ContactDonations(donor.id)) == [recorded]
    with pytest.raises(PermissionDeniedError):
        comptroller_crm.perform(_check(donor.id))


def test_a_comptroller_does_not_see_sensitive_notes(admin_crm: Crm, comptroller_crm: Crm) -> None:
    donor = admin_crm.create_contact({"kind": "person", "name": "Jane Smith"})
    admin_crm.add_note(donor.id, "Gave at the gala.")
    admin_crm.add_note(donor.id, "Going through a divorce.", sensitive=True)

    notes = comptroller_crm.get_contact(donor.id).notes

    assert [note.text for note in notes] == ["Gave at the gala."]
    assert not comptroller_crm.can_read_sensitive()


@dataclass(frozen=True)
class _Unregistered(Command[None]):
    permission: ClassVar[str] = "donations:donation.read"
    writes: ClassVar[bool] = False

    def handle(self, crm: Crm) -> None:
        raise AssertionError("The Pipeline ran a Command no plugin registered.")


def test_the_pipeline_refuses_a_command_no_plugin_registered(admin_crm: Crm) -> None:
    with pytest.raises(UnregisteredCommandError):
        admin_crm.perform(_Unregistered())


def test_a_plugin_registers_only_commands_that_need_its_own_permissions() -> None:
    with pytest.raises(ValueError, match="widgets: Permission"):
        register_command("widgets", _Unregistered)
