"""Erasure records, and the one way an erasure may change the audit trail (ADR 0007).

`contact_erasures` is audited like every core table. Its audit row, `contact_erasure.created`,
carries the Contact id and records what was erased and when.

An erasure must also take the erased content out of the earlier audit rows. Migration 0003
makes `audit_entries` append-only, so this migration opens one narrow exception:

- Inserting a `contact_erasures` row runs `redact_erased_history()`. It blanks the columns
  the row's `audit_redactions` names, in the audit rows of the erased Contact and of each
  Contact it absorbed in a merge. The insert needs an audit actor and leaves its own audit
  row, so every redaction is attributed and recorded.
- `protect_audit_entries()` allows an `UPDATE` only below the top level, where only a trigger
  runs. A direct `UPDATE` is refused, whatever the session sets.
- `check_audit_redaction()` refuses any `UPDATE` that does more than replace a column's change
  with `{"old": null, "new": null}`. The actor, time, event type, Contact id, and sequence of
  every row stay as they were, and no row gains or loses a column.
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

# Trigger names fire in alphabetical order, so `contact_erasures_audit` records the erasure
# before `contact_erasures_redact` runs.
ATTACH_REDACTION = """
CREATE FUNCTION redact_erased_history() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    erased_ids bigint[] := array_append(
        ARRAY(
            SELECT absorbed_contact_id FROM contact_merges
            WHERE kept_contact_id = NEW.contact_id
        ),
        NEW.contact_id
    );
    erased_id_texts text[] := ARRAY(SELECT unnest(erased_ids)::text);
    redacted_table text;
    redaction jsonb;
    redacted_columns text[];
    contact_columns text[];
BEGIN
    FOR redacted_table, redaction IN SELECT * FROM jsonb_each(NEW.audit_redactions) LOOP
        redacted_columns := ARRAY(SELECT jsonb_array_elements_text(redaction -> 'columns'));
        contact_columns := ARRAY(
            SELECT jsonb_array_elements_text(coalesce(redaction -> 'contact_columns', '[]'))
        );
        UPDATE audit_entries
        SET changes = (
            SELECT jsonb_object_agg(
                column_name,
                CASE WHEN column_name = ANY(redacted_columns)
                THEN '{"old": null, "new": null}'::jsonb
                ELSE change END
            )
            FROM jsonb_each(audit_entries.changes) AS changed(column_name, change)
        )
        WHERE audit_entries.table_name = redacted_table
            AND audit_entries.changes ?| redacted_columns
            AND (
                audit_entries.contact_id = ANY(erased_ids)
                OR EXISTS (
                    SELECT 1 FROM unnest(contact_columns) AS contact_column
                    WHERE audit_entries.changes #>> ARRAY[contact_column, 'old']
                            = ANY(erased_id_texts)
                        OR audit_entries.changes #>> ARRAY[contact_column, 'new']
                            = ANY(erased_id_texts)
                )
            );
    END LOOP;
    RETURN NULL;
END;
$$;

CREATE TRIGGER contact_erasures_redact
AFTER INSERT ON contact_erasures
FOR EACH ROW EXECUTE FUNCTION redact_erased_history();

CREATE OR REPLACE FUNCTION protect_audit_entries() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP IN ('INSERT', 'UPDATE') AND pg_trigger_depth() > 1 THEN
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

DETACH_REDACTION = """
DROP TRIGGER audit_entries_check_redaction ON audit_entries;
DROP FUNCTION check_audit_redaction();
DROP TRIGGER contact_erasures_redact ON contact_erasures;
DROP FUNCTION redact_erased_history();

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
                        help_text="The Contact fields, core and custom, that held a value.",
                        size=None,
                    ),
                ),
                ("notes_erased", models.PositiveIntegerField(help_text="Standard notes only.")),
                ("sensitive_notes_erased", models.PositiveIntegerField()),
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
                    "audit_redactions",
                    models.JSONField(
                        help_text=(
                            'Each audited table\'s redaction, as {"columns": [...], '
                            '"contact_columns": [...]}. `contact_columns` name the change keys '
                            "that also tie a row to the Contact."
                        )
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
        migrations.RunSQL(ATTACH_REDACTION, reverse_sql=DETACH_REDACTION),
    ]
