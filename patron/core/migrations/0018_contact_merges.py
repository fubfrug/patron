"""Tombstones of merged Contacts, audited by the triggers of ADR 0007.

The audit rows use the event noun `contact_merge` and carry the kept Contact's id. Their
changes name both Contacts, so `contact_merge.created` is the audit entry of a merge.
"""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models

ATTACH_TRIGGERS = """
CREATE TRIGGER contact_merges_audit
AFTER INSERT OR UPDATE OR DELETE ON contact_merges
FOR EACH ROW EXECUTE FUNCTION audit_row_change('contact_merge', 'kept_contact_id');

CREATE TRIGGER contact_merges_refuse_truncate
BEFORE TRUNCATE ON contact_merges
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_TRIGGERS = """
DROP TRIGGER contact_merges_refuse_truncate ON contact_merges;
DROP TRIGGER contact_merges_audit ON contact_merges;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0017_contact_layout"),
    ]

    operations = [
        migrations.CreateModel(
            name="ContactMerge",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("absorbed_contact_id", models.BigIntegerField(unique=True)),
                (
                    "kept_contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
            ],
            options={
                "db_table": "contact_merges",
            },
        ),
        migrations.RunSQL(ATTACH_TRIGGERS, reverse_sql=DETACH_TRIGGERS),
    ]
