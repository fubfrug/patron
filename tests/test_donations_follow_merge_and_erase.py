"""Donations follow a Contact through a merge and an erasure (issue #19).

These tests check results through `Crm` and Donations Commands, not by querying the Donations
tables, so they hold however the handlers store their records.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from patron.core import plugin_handlers
from patron.core.contact_erasure import EraseFailedError
from patron.core.contact_merge import MergeFailedError
from patron.core.crm import Crm
from patron.donations.commands import ContactDonations, DonationRecord, RecordDonation
from patron.donations.contact_handlers import keep_donations, move_donations


def _record(crm: Crm, donor_id: int, amount: str, check_number: str) -> DonationRecord:
    return crm.perform(
        RecordDonation(donor_id, date(2026, 3, 2), Decimal(amount), "check", check_number)
    )


def _check_numbers(crm: Crm, contact_id: int) -> list[str]:
    return sorted(donation.check_number for donation in crm.perform(ContactDonations(contact_id)))


def test_after_a_merge_the_kept_contact_has_every_donation_from_both(clerk_crm: Crm) -> None:
    kept = clerk_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = clerk_crm.create_contact({"kind": "person", "name": "María Ortega"})
    _record(clerk_crm, kept.id, "100", "1001")
    _record(clerk_crm, absorbed.id, "250", "2002")
    _record(clerk_crm, absorbed.id, "50", "2003")

    clerk_crm.merge_contacts(kept.id, absorbed.id)

    assert _check_numbers(clerk_crm, kept.id) == ["1001", "2002", "2003"]
    donations = clerk_crm.perform(ContactDonations(kept.id))
    assert {donation.donor_id for donation in donations} == {kept.id}


def test_after_an_erasure_the_donations_the_law_requires_still_report(
    clerk_crm: Crm, eraser_crm: Crm, comptroller_crm: Crm
) -> None:
    donor = clerk_crm.create_contact(
        {
            "kind": "person",
            "name": "Maria Ortega",
            "email": "maria@example.org",
            "street_address": "100 Main St",
        }
    )
    _record(clerk_crm, donor.id, "250", "2002")
    clerk_crm.perform(RecordDonation(donor.id, date(2026, 4, 1), Decimal("20"), "cash"))
    before = comptroller_crm.perform(ContactDonations(donor.id))

    eraser_crm.erase_contact(donor.id)

    assert comptroller_crm.perform(ContactDonations(donor.id)) == before
    erased = comptroller_crm.get_contact(donor.id)
    assert erased.fields["name"] == "Maria Ortega"
    assert erased.fields["street_address"] == "100 Main St"
    assert erased.fields["email"] == ""


def test_an_erasure_keeps_the_donation_audit_history_whole(
    clerk_crm: Crm, eraser_crm: Crm, comptroller_crm: Crm
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    _record(clerk_crm, donor.id, "250", "2002")

    eraser_crm.erase_contact(donor.id)

    [created] = [
        entry
        for entry in comptroller_crm.contact_history(donor.id)
        if entry.event_type == "donation.created"
    ]
    assert created.changes["amount"]["new"] == 250
    assert created.changes["check_number"]["new"] == "2002"


def test_a_failing_donations_merge_handler_rolls_back_the_merge(
    clerk_crm: Crm, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = clerk_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = clerk_crm.create_contact({"kind": "person", "name": "María Ortega"})
    clerk_crm.add_tag(absorbed.id, "Donor")
    _record(clerk_crm, absorbed.id, "250", "2002")

    def move_then_fail(kept_id: int, absorbed_id: int) -> None:
        move_donations(kept_id, absorbed_id)
        raise RuntimeError("Donations failed after moving its records")

    monkeypatch.setitem(plugin_handlers._merge_handlers, "donations", move_then_fail)

    with pytest.raises(MergeFailedError, match="Merge failed: donations"):
        clerk_crm.merge_contacts(kept.id, absorbed.id)

    assert clerk_crm.get_contact(absorbed.id).id == absorbed.id
    assert clerk_crm.contact_tags(absorbed.id) == ["Donor"]
    assert _check_numbers(clerk_crm, absorbed.id) == ["2002"]
    assert _check_numbers(clerk_crm, kept.id) == []


def test_a_failing_donations_erase_handler_rolls_back_the_erasure(
    clerk_crm: Crm, eraser_crm: Crm, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = clerk_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "email": "maria@example.org"}
    )
    clerk_crm.add_note(donor.id, "Talks about manatees.")
    _record(clerk_crm, donor.id, "250", "2002")

    def keep_then_fail(contact_id: int) -> None:
        keep_donations(contact_id)
        raise RuntimeError("Donations failed during the erasure")

    monkeypatch.setitem(plugin_handlers._erase_handlers, "donations", keep_then_fail)

    with pytest.raises(EraseFailedError, match="Erase failed: donations"):
        eraser_crm.erase_contact(donor.id)

    after = eraser_crm.get_contact(donor.id)
    assert after.fields["email"] == "maria@example.org"
    assert after.fields["do_not_contact"] is False
    assert [note.text for note in after.notes] == ["Talks about manatees."]
    assert _check_numbers(clerk_crm, donor.id) == ["2002"]
