"""Erasure records, and the one way an erasure may change the audit trail (ADR 0007).

`contact_erasures` is audited like every core table. Its audit row, `contact_erasure.created`,
carries the Contact id and records what was erased and when.

An erasure must also take the erased content out of the earlier audit rows. Migration 0003
makes `audit_entries` append-only, so this migration opens one narrow exception:

- `protect_audit_entries()` allows an `UPDATE` only while the transaction setting
  `patron.audit_redaction` is `on`. Only an erasure sets it, in `contact_erasure`.
- `check_audit_redaction()` refuses any such `UPDATE` that does more than replace a column's
  change with `{"old": null, "new": null}`. The actor, time, event type, Contact id, and
  sequence of every row stay as they were, and no row can gain or lose a column.

The database enforces only that shape. Which rows and columns an erasure blanks is
`contact_erasure.AUDIT_REDACTIONS`.
"""

from __future__ import annotations

import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models

ATTACH_TRIGGERS = """
CREATE TRIGGER contact_erasures_audit
AFTER INSERT OR UPDATE OR DELETE ON contact_erasures
FOR EACH ROW EXECUTE FUNCTION audit_row_change('contact_erasure', 'contact_id');

CREATE TRIGGER contact_erasures_refuse_truncate
BEFORE TRUNCATE ON contact_erasures
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_TRIGGERS = """
DROP TRIGGER contact_erasures_refuse_truncate ON contact_erasures;
DROP TRIGGER contact_erasures_audit ON contact_erasures;
"""

ALLOW_REDACTION = """
CREATE OR REPLACE FUNCTION protect_audit_entries() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' AND pg_trigger_depth() > 1 THEN
        RETURN NULL;
    END IF;
    IF TG_OP = 'UPDATE' AND current_setting('patron.audit_redaction', true) = 'on' THEN
        RETURN NULL;
    END IF;
    RAISE EXCEPTION 'Refused % on audit_entries. Only the audit trigger writes the audit trail.',
        TG_OP;
END;
$$;

CREATE FUNCTION check_audit_redaction() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (to_jsonb(NEW) - 'changes') IS DISTINCT FROM (to_jsonb(OLD) - 'changes') THEN
        RAISE EXCEPTION 'Refused a redaction that changes more than the changes of an audit row.';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM jsonb_each(OLD.changes) AS old_change
        FULL JOIN jsonb_each(NEW.changes) AS new_change ON old_change.key = new_change.key
        WHERE old_change.key IS NULL
            OR new_change.key IS NULL
            OR (
                new_change.value IS DISTINCT FROM old_change.value
                AND new_change.value <> '{"old": null, "new": null}'::jsonb
            )
    ) THEN
        RAISE EXCEPTION 'Refused a redaction that does more than blank values in an audit row.';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER audit_entries_check_redaction
BEFORE UPDATE ON audit_entries
FOR EACH ROW EXECUTE FUNCTION check_audit_redaction();
"""

REFUSE_REDACTION = """
DROP TRIGGER audit_entries_check_redaction ON audit_entries;
DROP FUNCTION check_audit_redaction();

CREATE OR REPLACE FUNCTION protect_audit_entries() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' AND pg_trigger_depth() > 1 THEN
        RETURN NULL;
    END IF;
    RAISE EXCEPTION 'Refused % on audit_entries. Only the audit trigger writes the audit trail.',
        TG_OP;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0019_admin_erases_contacts"),
    ]

    operations = [
        migrations.CreateModel(
            name="ContactErasure",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "erased_fields",
                    django.contrib.postgres.fields.ArrayField(
                        base_field=models.CharField(max_length=100),
                        help_text=(
                            "The Contact columns that held a value. "
                            "`custom_values` covers custom fields."
                        ),
                        size=None,
                    ),
                ),
                ("notes_erased", models.PositiveIntegerField()),
                ("tags_erased", models.PositiveIntegerField()),
                ("relationships_erased", models.PositiveIntegerField()),
                (
                    "plugins",
                    django.contrib.postgres.fields.ArrayField(
                        base_field=models.CharField(max_length=100),
                        help_text="The plugins whose erase handler ran.",
                        size=None,
                    ),
                ),
                (
                    "contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
            ],
            options={
                "db_table": "contact_erasures",
            },
        ),
        migrations.RunSQL(ATTACH_TRIGGERS, reverse_sql=DETACH_TRIGGERS),
        migrations.RunSQL(ALLOW_REDACTION, reverse_sql=REFUSE_REDACTION),
    ]
