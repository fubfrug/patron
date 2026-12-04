"""Installed plugins, Admin notices, and the links that let preset upgrades raise notices.

Both new tables get the audit triggers of ADR 0007, like every core table. A Role's
Permissions lose their field validator: `Role.clean()` checks them against a catalogue that
now includes the Permissions of installed plugins.
"""

from __future__ import annotations

import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models

# Each new audited table, with the event noun its audit rows use, such as `plugin.created`.
AUDITED_TABLES = {"installed_plugins": "plugin", "notices": "notice"}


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
    dependencies = [
        ("core", "0010_invitations_and_two_step_roles"),
    ]

    operations = [
        migrations.CreateModel(
            name="InstalledPlugin",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                ("enabled", models.BooleanField(default=True)),
            ],
            options={
                "db_table": "installed_plugins",
            },
        ),
        migrations.CreateModel(
            name="Notice",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("message", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("dismissed", models.BooleanField(default=False)),
            ],
            options={
                "db_table": "notices",
            },
        ),
        migrations.AddField(
            model_name="role",
            name="cloned_from",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="clones",
                to="core.role",
            ),
        ),
        migrations.AddField(
            model_name="role",
            name="plugin",
            field=models.CharField(
                blank=True, help_text="The plugin that ships this preset, if any.", max_length=100
            ),
        ),
        migrations.AlterField(
            model_name="role",
            name="permissions",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.CharField(max_length=100), blank=True, default=list, size=None
            ),
        ),
        *(
            migrations.RunSQL(attach_triggers(table, noun), reverse_sql=detach_triggers(table))
            for table, noun in AUDITED_TABLES.items()
        ),
    ]
