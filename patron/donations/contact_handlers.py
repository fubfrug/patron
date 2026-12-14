"""How Donations follow a Contact through a merge and an erasure.

The core runs both handlers inside its merge and erase transactions, so they do no outside I/O.
"""

from __future__ import annotations

from patron.donations.corporate_or_labor_donors import move_mark_in_merge
from patron.donations.models import Donation


def move_donations(kept_id: int, absorbed_id: int) -> None:
    """The merge handler: the kept Contact takes every Donation of the absorbed Contact.

    It also takes the absorbed Contact's Corporate or labor mark.
    """
    Donation.objects.filter(donor_id=absorbed_id).update(donor_id=kept_id)
    move_mark_in_merge(kept_id, absorbed_id)


def keep_donations(contact_id: int) -> None:
    """The erase handler: an erasure keeps every Donation and its audit history.

    A Donation holds only what campaign finance law requires the organization to keep: who
    gave, when, how much, by what Payment method, and who entered it. The core keeps the
    Donor's name and mailing address, so each Donation still reports in full.
    The Corporate or labor mark stays too, because the law keeps that money apart.
    """
