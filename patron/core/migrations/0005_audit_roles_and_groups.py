"""Attach the audit triggers of ADR 0007 to the Role and Group tables.

Changes to access are audited like changes to Contacts. These rows hold no Contact id, so
`audit_row_change()` now takes its Contact id column as an optional second argument. A
trigger that leaves it out writes audit rows whose `contact_id` is null. The reverse keeps
the new function, because it still accepts every trigger the old one did.
"""

from __future__ import annotations

from django.db import migrations

# Only the Contact id line differs from 0002: it reads TG_ARGV[1] only when one was given.
MAKE_CONTACT_COLUMN_OPTIONAL = """
CREATE OR REPLACE FUNCTION audit_row_change() RETURNS trigger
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
        CASE WHEN TG_NARGS > 1 THEN (current_row ->> TG_ARGV[1])::bigint END,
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

# Each audited table, with the event noun its audit rows use, such as `group_member.created`.
AUDITED_TABLES = {
    "roles": "role",
    "groups": "group",
    "group_roles": "group_role",
    "group_members": "group_member",
}


def attach_triggers(table: str, event_noun: str) -> str:
    return f"""
CREATE TRIGGER {table}_audit
AFTER INSERT OR UPDATE OR DELETE ON {table}
FOR EACH ROW EXECUTE FUNCTION audit_row_change('{event_noun}');

CREATE TRIGGER {table}_refuse_truncate
BEFORE TRUNCATE ON {table}
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""


def detach_triggers(table: str) -> str:
    return (
        f"DROP TRIGGER {table}_refuse_truncate ON {table}; DROP TRIGGER {table}_audit ON {table};"
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0004_roles_and_groups")]

    operations = [
        migrations.RunSQL(MAKE_CONTACT_COLUMN_OPTIONAL, reverse_sql=migrations.RunSQL.noop),
        *(
            migrations.RunSQL(attach_triggers(table, noun), reverse_sql=detach_triggers(table))
            for table, noun in AUDITED_TABLES.items()
        ),
    ]
