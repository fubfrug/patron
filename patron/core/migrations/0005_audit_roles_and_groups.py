"""Attach the audit triggers of ADR 0007 to the Role and Group tables.

Changes to access are audited like changes to Contacts. These rows hold no Contact id, so
each trigger names `contact_id` as the Contact id column, which these tables don't have. The
audit row's `contact_id` is then null.
"""

from __future__ import annotations

from django.db import migrations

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
FOR EACH ROW EXECUTE FUNCTION audit_row_change('{event_noun}', 'contact_id');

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
        migrations.RunSQL(attach_triggers(table, noun), reverse_sql=detach_triggers(table))
        for table, noun in AUDITED_TABLES.items()
    ]
