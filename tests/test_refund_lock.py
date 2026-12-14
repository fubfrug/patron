"""Refunds, voids, and batch adds lock the Donation's row, so two writes at once can't break a rule.

Two refunds at once could together give back more than the Donation brought in, and a refund
beside a void of its original could leave a live refund on a voided Donation. A void beside an
add to a Deposit batch could put a voided Donation in the batch. Each of these writes locks the
Donation's row with `SELECT ... FOR UPDATE` and checks again under the lock.

A test runs in one transaction, so it can't start a second write to watch it wait. A second
connection can't see the test's uncommitted rows either, and a transactional test can't empty
the Donations table, which refuses `TRUNCATE` and `DELETE`. So each test runs one write, then
asks PostgreSQL whether the test's transaction holds a `FOR UPDATE` lock on the Donations
table. `FOR UPDATE` takes the table's `RowShareLock`. An insert or an update alone does not.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest
from django.db import connection

from patron.core.crm import Crm
from patron.donations.commands import DonationRecord, RecordDonation
from patron.donations.deposit_batch_commands import AddToDepositBatch, CreateDepositBatch
from patron.donations.refunds_and_voids import RecordRefund, VoidDonation

type Write = Callable[[Crm, Crm, DonationRecord], object]


def holds_row_lock_on_donations() -> bool:
    """Whether this transaction has run `SELECT ... FOR UPDATE` on the Donations table."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM pg_locks
                WHERE pid = pg_backend_pid()
                  AND relation = 'donations'::regclass
                  AND mode = 'RowShareLock'
            )
            """
        )
        [(held,)] = cursor.fetchall()
    return bool(held)


@pytest.mark.parametrize(
    "write",
    [
        lambda clerk, comptroller, check: clerk.perform(
            RecordRefund(check.id, date(2026, 4, 1), Decimal("150"))
        ),
        lambda clerk, comptroller, check: comptroller.perform(
            VoidDonation(check.id, "Entered twice.")
        ),
        lambda clerk, comptroller, check: clerk.perform(
            AddToDepositBatch(clerk.perform(CreateDepositBatch(date(2026, 3, 6))).id, (check.id,))
        ),
    ],
    ids=["refund", "void", "add to a deposit batch"],
)
def test_a_refund_a_void_or_a_batch_add_takes_a_row_lock_on_donations(
    clerk_crm: Crm, comptroller_crm: Crm, write: Write
) -> None:
    donor = clerk_crm.create_contact({"kind": "person", "name": "Jane Smith"})
    check = clerk_crm.perform(
        RecordDonation(donor.id, date(2026, 3, 2), Decimal("250"), "check", "1042")
    )
    assert not holds_row_lock_on_donations()

    write(clerk_crm, comptroller_crm, check)

    assert holds_row_lock_on_donations()
