"""Corporate or labor Donors: the one place Donations code reads and sets the mark.

Later code keeps these Donors' money off Schedule A1, out of every Donation Program, and on
the PTY-CORP list. It reads the mark here and nowhere else.
"""

from __future__ import annotations

from collections.abc import Mapping

from patron.donations.models import CorporateOrLaborDonor


def may_be_marked(contact_fields: Mapping[str, object]) -> bool:
    """Say whether a Contact with these fields can be a Corporate or labor Donor.

    Only an organization can. Anyone can be unmarked.
    """
    return contact_fields.get("kind") == "organization"


def is_corporate_or_labor_donor(contact_id: int) -> bool:
    """Say whether staff marked the Contact as a Corporate or labor Donor."""
    return CorporateOrLaborDonor.objects.filter(donor_id=contact_id).exists()


def set_corporate_or_labor_mark(contact_id: int, *, marked: bool) -> None:
    """Mark or unmark the Contact. Setting the mark it already has changes nothing."""
    if marked:
        CorporateOrLaborDonor.objects.get_or_create(donor_id=contact_id)
        return
    CorporateOrLaborDonor.objects.filter(donor_id=contact_id).delete()


def move_mark_in_merge(kept_id: int, absorbed_id: int) -> None:
    """Mark the kept Contact if the absorbed Contact was marked, so no mark is lost."""
    absorbed_mark = CorporateOrLaborDonor.objects.filter(donor_id=absorbed_id)
    if is_corporate_or_labor_donor(kept_id):
        absorbed_mark.delete()
        return
    absorbed_mark.update(donor_id=kept_id)
