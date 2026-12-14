"""Audit triggers on plugin tables (ADR 0007).

A Feature plugin lists its audited models in its `AppConfig`, each with the Permission that
lets a reader see the model's rows in a Contact's history:

    audited_models = {"Donation": "donations:donation.read"}

The plugin's migration attaches the core's audit trigger to each one's table:

    operations = [..., attach_audit_trigger("donations", "donation", "donor_id")]

`migrate` then refuses to finish while a listed table exists with no trigger, so a plugin
can't forget one.

A table whose rows must never be deleted, such as Donations, also gets `refuse_delete_trigger`.
"""

from __future__ import annotations

from collections.abc import Iterator

from django.apps import apps
from django.db import connection, migrations
from django.db.models import Model


def attach_audit_trigger(
    table: str, event_noun: str, contact_column: str | None = None
) -> migrations.RunSQL:
    """Return the migration operation that audits every write to `table`.

    Args:
        table: The plugin table to audit.
        event_noun: The start of each audit row's event type: `donation` gives
            `donation.created`, `donation.updated`, and `donation.deleted`.
        contact_column: The column holding the Contact id the audit row records. Leave it out
            for a table whose rows belong to no Contact: their audit rows have no Contact id.
    """
    trigger_arguments = f"'{event_noun}'"
    if contact_column is not None:
        trigger_arguments += f", '{contact_column}'"
    return migrations.RunSQL(
        f"""
        CREATE TRIGGER {table}_audit
        AFTER INSERT OR UPDATE OR DELETE ON {table}
        FOR EACH ROW EXECUTE FUNCTION audit_row_change({trigger_arguments});

        CREATE TRIGGER {table}_refuse_truncate
        BEFORE TRUNCATE ON {table}
        FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
        """,
        reverse_sql=(
            f"DROP TRIGGER {table}_refuse_truncate ON {table};"
            f" DROP TRIGGER {table}_audit ON {table};"
        ),
    )


def refuse_delete_trigger(table: str, message: str) -> migrations.RunSQL:
    """Return the migration operation that refuses every delete from `table` with `message`.

    It holds for raw SQL too. Removing the plugin is the one path that may still delete the
    rows (migration `core.0027_refuse_delete`).
    """
    quoted_message = message.replace("'", "''")
    return migrations.RunSQL(
        f"""
        CREATE TRIGGER {table}_refuse_delete
        BEFORE DELETE ON {table}
        FOR EACH ROW EXECUTE FUNCTION refuse_delete('{quoted_message}');
        """,
        reverse_sql=f"DROP TRIGGER {table}_refuse_delete ON {table};",
    )


def audited_plugin_tables() -> dict[str, str]:
    """Return each loaded plugin's audited tables, with the Permission that reads their rows."""
    return {model._meta.db_table: permission for model, permission in _audited_models()}


def missing_audit_triggers() -> list[str]:
    """Name each audited plugin table that exists but has no audit trigger, in name order.

    A table that does not exist yet, before its plugin's first migration or after a rollback,
    needs no trigger.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tables.relname
            FROM pg_class tables
            WHERE tables.relname = ANY(%s)
              AND tables.relkind = 'r'
              AND NOT EXISTS (
                  SELECT 1
                  FROM pg_trigger triggers
                  JOIN pg_proc functions ON functions.oid = triggers.tgfoid
                  WHERE triggers.tgrelid = tables.oid
                    AND functions.proname = 'audit_row_change'
              )
            ORDER BY tables.relname
            """,
            [list(audited_plugin_tables())],
        )
        return [name for (name,) in cursor.fetchall()]


def _audited_models() -> Iterator[tuple[type[Model], str]]:
    for app_config in apps.get_app_configs():
        for model_name, permission in getattr(app_config, "audited_models", {}).items():
            yield app_config.get_model(model_name), permission
