"""Corporate or labor Donors: the one place Donations code reads and sets the mark.

Later code keeps these Donors' money off Schedule A1, out of every Donation Program, and on
the PTY-CORP list. It reads the mark here and nowhere else.
"""

from __future__ import annotations

from patron.donations.models import CorporateOrLaborDonor


def is_corporate_or_labor_donor(contact_id: int) -> bool:
    """Say whether staff marked the Contact as a Corporate or labor Donor."""
    return CorporateOrLaborDonor.objects.filter(donor_id=contact_id).exists()


def set_corporate_or_labor_mark(contact_id: int, *, marked: bool) -> None:
    """Mark or unmark the Contact. Setting the mark it already has changes nothing."""
    if marked:
        CorporateOrLaborDonor.objects.get_or_create(donor_id=contact_id)
        return
    CorporateOrLaborDonor.objects.filter(donor_id=contact_id).delete()
