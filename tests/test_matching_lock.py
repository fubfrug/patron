"""Seam 1: matching and every merge take the one matching lock.

`find_or_suggest` picks existing Contacts, then records Suggested matches with them. A merge
that deleted one of them in between would make that insert fail. So matching and merging take
one PostgreSQL advisory lock, and each waits while another transaction holds it.

A test runs in one transaction, so these tests can't start a second operation to watch it
wait. Each test instead runs one operation, then asks a second connection whether it could
take the lock. It can't while the test's transaction holds it.
"""

from __future__ import annotations

from collections.abc import Callable

import psycopg
import pytest
from django.contrib.auth.models import User
from django.db import connection

from patron.core.audit_actor import audited_transaction, user_actor
from patron.core.contact_matching import MATCHING_LOCK_KEY, Reason, suggest
from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm

MARIA = {"kind": "person", "name": "Maria Ortega", "postal_code": "76104"}

type Operation = Callable[[Crm, ContactRecord, ContactRecord, int], object]


def lock_is_free() -> bool:
    """Ask a second connection to take the matching lock, and release it if it could."""
    settings = connection.settings_dict
    with psycopg.connect(
        host=settings["HOST"],
        port=settings["PORT"],
        dbname=settings["NAME"],
        user=settings["USER"],
        password=settings["PASSWORD"],
        autocommit=True,
    ) as other:
        [(taken,)] = other.execute("SELECT pg_try_advisory_lock(%s)", [MATCHING_LOCK_KEY])
        if taken:
            other.execute("SELECT pg_advisory_unlock(%s)", [MATCHING_LOCK_KEY])
        return bool(taken)


@pytest.mark.parametrize(
    "operation",
    [
        lambda crm, maria, newcomer, match_id: crm.find_or_suggest(MARIA),
        lambda crm, maria, newcomer, match_id: crm.merge_contacts(maria.id, newcomer.id),
        lambda crm, maria, newcomer, match_id: crm.resolve_suggested_match(match_id, confirm=True),
        lambda crm, maria, newcomer, match_id: crm.resolve_suggested_match(match_id, confirm=False),
    ],
    ids=["find_or_suggest", "merge_contacts", "confirm", "reject"],
)
def test_matching_and_merging_hold_the_matching_lock(
    crm: Crm, staff_user: User, operation: Operation
) -> None:
    maria = crm.create_contact(MARIA)
    newcomer = crm.create_contact(MARIA)
    # Recorded directly, because `find_or_suggest` would take the lock during setup.
    with audited_transaction(user_actor(staff_user)):
        suggest(newcomer.id, {maria.id: Reason.NAME_AND_ZIP})
    [match] = crm.suggested_matches()
    assert lock_is_free()

    operation(crm, maria, newcomer, match.id)

    assert not lock_is_free()
