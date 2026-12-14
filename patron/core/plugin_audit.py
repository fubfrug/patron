"""Audit triggers on plugin tables (ADR 0007).

A Feature plugin lists its audited models in its `AppConfig`, each with the Permission that
lets a reader see the model's rows in a Contact's history:

    audited_models = {"Donation": "donations:donation.read"}

The plugin's migration attaches the core's audit trigger to each one's table:

    operations = [..., attach_audit_trigger("donations", "donation", "donor_id")]

`migrate` then refuses to finish while a listed table has no trigger, so a plugin can't
forget one.
"""

from __future__ import annotations

from collections.abc import Iterator

from django.apps import AppConfig, apps
from django.db import connection, migrations
from django.db.models import Model


def attach_audit_trigger(table: str, event_noun: str, contact_column: str) -> migrations.RunSQL:
    """Return the migration operation that audits every write to `table`.

    Args:
        table: The plugin table to audit.
        event_noun: The start of each audit row's event type: `donation` gives
            `donation.created`, `donation.updated`, and `donation.deleted`.
        contact_column: The column holding the Contact id the audit row records.
    """
    return migrations.RunSQL(
        f"""
        CREATE TRIGGER {table}_audit
        AFTER INSERT OR UPDATE OR DELETE ON {table}
        FOR EACH ROW EXECUTE FUNCTION audit_row_change('{event_noun}', '{contact_column}');

        CREATE TRIGGER {table}_refuse_truncate
        BEFORE TRUNCATE ON {table}
        FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
        """,
        reverse_sql=(
            f"DROP TRIGGER {table}_refuse_truncate ON {table};"
            f" DROP TRIGGER {table}_audit ON {table};"
        ),
    )


def audited_plugin_tables() -> dict[str, str]:
    """Return each loaded plugin's audited tables, with the Permission that reads their rows."""
    return {model._meta.db_table: permission for model, permission in _audited_models()}


def missing_audit_triggers() -> list[str]:
    """Name each audited plugin table that has no audit trigger, in name order."""
    tables = audited_plugin_tables()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tables.relname
            FROM pg_trigger triggers
            JOIN pg_class tables ON tables.oid = triggers.tgrelid
            JOIN pg_proc functions ON functions.oid = triggers.tgfoid
            WHERE functions.proname = 'audit_row_change' AND tables.relname = ANY(%s)
            """,
            [list(tables)],
        )
        audited = {name for (name,) in cursor.fetchall()}
    return sorted(set(tables) - audited)


def _audited_models() -> Iterator[tuple[type[Model], str]]:
    for app_config in apps.get_app_configs():
        for model_name, permission in _declared(app_config).items():
            yield app_config.get_model(model_name), permission


def _declared(app_config: AppConfig) -> dict[str, str]:
    return getattr(app_config, "audited_models", {})
