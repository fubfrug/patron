"""The audit actor: who the audit trigger records for each write (ADR 0007).

The actor lives in the PostgreSQL setting `patron.audit_actor`. The pipeline sets it for
one transaction. Migrations set it for the whole `migrate` run, as the system actor.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from django.contrib.auth.models import User
from django.db import connection, connections, transaction

AUDIT_ACTOR_SETTING = "patron.audit_actor"

# The named system actor that migrations write as. Audit rows show this value as their actor.
MIGRATION_ACTOR = "system:migrations"

# The named system actor for an operator's management commands, such as `add_group_member`.
COMMAND_LINE_ACTOR = "system:command-line"

# The named system actor that updates plugin preset Roles at startup, in `sync_plugins`.
PLUGIN_SYNC_ACTOR = "system:plugin-sync"

# The named system actor for Group membership that a directory sign-in adds or removes.
DIRECTORY_ACTOR = "system:directory"


def user_actor(user: User) -> str:
    """Return the audit actor that names a signed-in user, such as `user:42`."""
    return f"user:{user.pk}"


@contextmanager
def audited_transaction(actor: str) -> Iterator[None]:
    """Run the block in a transaction whose writes the audit trigger records as `actor`.

    When the block ends, the actor goes back to what it was before. Inside an outer
    transaction, a transaction-local setting would otherwise outlive this block and let a
    later write in that transaction borrow the actor. If the block raises, rolling back the
    savepoint restores the setting.
    """
    with transaction.atomic():
        previous_actor = _set_transaction_actor(actor)
        yield
        _set_transaction_actor(previous_actor)


def _set_transaction_actor(actor: str) -> str:
    """Set the actor for the current transaction and return the actor it replaces."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT coalesce(current_setting(%s, true), '')", [AUDIT_ACTOR_SETTING])
        (previous_actor,) = cursor.fetchone()
        cursor.execute("SELECT set_config(%s, %s, true)", [AUDIT_ACTOR_SETTING, actor])
    return previous_actor


@contextmanager
def migrations_as_system_actor(using: str) -> Iterator[None]:
    """Make the system actor this connection's actor for the whole `migrate` run.

    Each migration runs in its own transaction, so a transaction-local actor would not last.
    The session setting is cleared when the block ends, whether `migrate` succeeds or fails,
    so a later write on the same connection can't borrow the system actor.
    """
    _set_session_actor(using, MIGRATION_ACTOR)
    try:
        yield
    finally:
        _set_session_actor(using, "")


def _set_session_actor(using: str, actor: str) -> None:
    with connections[using].cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, false)", [AUDIT_ACTOR_SETTING, actor])
