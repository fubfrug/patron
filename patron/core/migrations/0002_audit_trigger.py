"""Attach the audit triggers of ADR 0007 to the `contacts` table.

`audit_row_change()` is shared by every audited table. It refuses a write when no audit
actor is set, so raw SQL and bulk updates can't skip the audit trail. Its two trigger
arguments are the event noun (`contact` gives `contact.created`) and the column that holds
the Contact id.

`refuse_truncate()` blocks `TRUNCATE`, which skips row triggers. Delete rows instead, so
each one is audited.
"""

from __future__ import annotations

from django.db import migrations

CREATE_AUDIT_FUNCTION = """
CREATE FUNCTION audit_row_change() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    old_row jsonb := CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE to_jsonb(OLD) END;
    new_row jsonb := CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE to_jsonb(NEW) END;
    current_row jsonb := coalesce(new_row, old_row);
    actor text := current_setting('patron.audit_actor', true);
BEGIN
    IF coalesce(actor, '') = '' THEN
        RAISE EXCEPTION 'Refused a write to % with no audit actor. Write through Crm.',
            TG_TABLE_NAME;
    END IF;
    INSERT INTO audit_entries (
        occurred_at, actor, event_type, contact_id, table_name, row_id, changes
    )
    SELECT
        now(),
        actor,
        TG_ARGV[0] || CASE TG_OP
            WHEN 'INSERT' THEN '.created'
            WHEN 'UPDATE' THEN '.updated'
            ELSE '.deleted'
        END,
        (current_row ->> TG_ARGV[1])::bigint,
        TG_TABLE_NAME,
        (current_row ->> 'id')::bigint,
        coalesce(
            jsonb_object_agg(
                changed.column_name,
                jsonb_build_object(
                    'old', old_row -> changed.column_name,
                    'new', new_row -> changed.column_name
                )
            ),
            '{}'::jsonb
        )
    FROM jsonb_object_keys(current_row) AS changed(column_name)
    WHERE (old_row -> changed.column_name) IS DISTINCT FROM (new_row -> changed.column_name);
    RETURN NULL;
END;
$$;
"""

CREATE_REFUSE_TRUNCATE_FUNCTION = """
CREATE FUNCTION refuse_truncate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Refused TRUNCATE of %, which would skip the audit trail.', TG_TABLE_NAME;
END;
$$;
"""

ATTACH_TO_CONTACTS = """
CREATE TRIGGER contacts_audit
AFTER INSERT OR UPDATE OR DELETE ON contacts
FOR EACH ROW EXECUTE FUNCTION audit_row_change('contact', 'id');

CREATE TRIGGER contacts_refuse_truncate
BEFORE TRUNCATE ON contacts
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_contacts_and_audit_entries"),
    ]

    operations = [
        migrations.RunSQL(CREATE_AUDIT_FUNCTION, reverse_sql="DROP FUNCTION audit_row_change();"),
        migrations.RunSQL(
            CREATE_REFUSE_TRUNCATE_FUNCTION, reverse_sql="DROP FUNCTION refuse_truncate();"
        ),
        migrations.RunSQL(
            ATTACH_TO_CONTACTS,
            reverse_sql=(
                "DROP TRIGGER contacts_refuse_truncate ON contacts;"
                " DROP TRIGGER contacts_audit ON contacts;"
            ),
        ),
    ]
