"""Seam 1: every write to a Contact leaves an audit row, and no write can skip it (ADR 0007)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import ProgrammingError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from patron.core.crm import Crm
from patron.core.models import Contact
from tests.migration_writer import MIGRATION_CONTACT_ID

NO_ACTOR = "with no audit actor"


def test_creating_a_contact_writes_an_audit_row(crm: Crm, staff_user: User) -> None:
    before = timezone.now()
    contact = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})

    [entry] = crm.contact_history(contact.id)

    assert entry.actor == f"user:{staff_user.pk}"
    assert entry.event_type == "contact.created"
    assert entry.contact_id == contact.id
    assert before - timedelta(seconds=5) <= entry.occurred_at <= timezone.now()
    assert entry.changes["name"] == {"old": None, "new": "Tarrant Labor Council"}
    assert entry.changes["kind"] == {"old": None, "new": "organization"}


def test_updating_a_contact_records_what_changed_in_sequence(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    crm.update_contact(contact.id, {"preferred_name": "Bobby"})
    crm.update_contact(contact.id, {"preferred_name": "Robert", "phone": "817-555-0101"})

    created, first_update, second_update = crm.contact_history(contact.id)
    assert created.sequence < first_update.sequence < second_update.sequence
    assert first_update.event_type == "contact.updated"
    assert first_update.contact_id == contact.id
    assert first_update.changes == {"preferred_name": {"old": "", "new": "Bobby"}}
    assert second_update.changes == {
        "preferred_name": {"old": "Bobby", "new": "Robert"},
        "phone": {"old": "", "new": "817-555-0101"},
    }


def test_a_raw_sql_insert_with_no_actor_fails(db: None) -> None:
    with pytest.raises(ProgrammingError, match=NO_ACTOR), connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO contacts (
                kind, name, preferred_name, form_of_address, email, phone, street_address,
                city, state, postal_code, preferred_contact_method, do_not_contact
            )
            VALUES ('person', 'Sneaky', '', '', '', '', '', '', '', '', '', false)
            """
        )


def test_a_raw_sql_update_with_no_actor_fails(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    with pytest.raises(ProgrammingError, match=NO_ACTOR), connection.cursor() as cursor:
        cursor.execute("UPDATE contacts SET name = 'Changed' WHERE id = %s", [contact.id])


def test_a_raw_sql_delete_with_no_actor_fails(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    with pytest.raises(ProgrammingError, match=NO_ACTOR), connection.cursor() as cursor:
        cursor.execute("DELETE FROM contacts WHERE id = %s", [contact.id])


def test_a_truncate_fails(crm: Crm) -> None:
    crm.create_contact({"kind": "person", "name": "Bob Smith"})

    with pytest.raises(ProgrammingError, match="TRUNCATE"), connection.cursor() as cursor:
        cursor.execute("TRUNCATE contacts CASCADE")


def test_an_orm_save_with_no_actor_fails(db: None) -> None:
    with pytest.raises(ProgrammingError, match=NO_ACTOR):
        Contact.objects.create(kind="person", name="Sneaky")


def test_a_bulk_update_with_no_actor_fails(crm: Crm) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    with pytest.raises(ProgrammingError, match=NO_ACTOR):
        Contact.objects.filter(pk=contact.id).update(do_not_contact=True)


def test_the_actor_does_not_outlive_the_crm_call(crm: Crm) -> None:
    """Each test runs inside one transaction, as a request inside an outer transaction would.

    A transaction-local actor would last until that outer transaction ends, so a later bare
    write in it would borrow the actor. The pipeline must hand the actor back.
    """
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})
    crm.update_contact(contact.id, {"preferred_name": "Bobby"})

    with pytest.raises(ProgrammingError, match=NO_ACTOR):
        Contact.objects.filter(pk=contact.id).update(do_not_contact=True)


def test_migrations_write_as_the_named_system_actor(crm: Crm) -> None:
    [entry] = crm.contact_history(MIGRATION_CONTACT_ID)

    assert entry.actor == "system:migrations"
    assert entry.event_type == "contact.created"


@pytest.mark.parametrize(
    "tampering",
    [
        "DELETE FROM audit_entries",
        "UPDATE audit_entries SET actor = 'someone else'",
        "TRUNCATE audit_entries",
        """
        INSERT INTO audit_entries (
            occurred_at, actor, event_type, contact_id, table_name, row_id, changes
        )
        VALUES (now(), 'forger', 'contact.updated', 1, 'contacts', 1, '{}')
        """,
    ],
)
def test_audit_rows_cannot_be_changed_or_forged(crm: Crm, tampering: str) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})

    # The savepoint lets the test read the trail again after the refused statement.
    with pytest.raises(ProgrammingError, match="audit trail"), transaction.atomic():
        connection.cursor().execute(tampering)

    assert len(crm.contact_history(contact.id)) == 1


def test_a_failed_migrate_does_not_leave_the_system_actor_set(
    db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_partway(*_arguments: object, **_options: object) -> None:
        raise RuntimeError("a migration failed")

    monkeypatch.setattr(MigrationExecutor, "migrate", fail_partway)
    with pytest.raises(RuntimeError, match="a migration failed"):
        call_command("migrate", verbosity=0)

    with pytest.raises(ProgrammingError, match=NO_ACTOR):
        Contact.objects.create(kind="person", name="Sneaky")
