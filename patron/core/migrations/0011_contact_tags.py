"""Tags on Contacts, audited by the triggers of ADR 0007 under the event noun `contact_tag`."""

from __future__ import annotations

import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models

ATTACH_TRIGGERS = """
CREATE TRIGGER contact_tags_audit
AFTER INSERT OR UPDATE OR DELETE ON contact_tags
FOR EACH ROW EXECUTE FUNCTION audit_row_change('contact_tag', 'contact_id');

CREATE TRIGGER contact_tags_refuse_truncate
BEFORE TRUNCATE ON contact_tags
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_TRIGGERS = """
DROP TRIGGER contact_tags_refuse_truncate ON contact_tags;
DROP TRIGGER contact_tags_audit ON contact_tags;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0010_invitations_and_two_step_roles")]

    operations = [
        migrations.CreateModel(
            name="Tag",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=100)),
                (
                    "contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tags",
                        to="core.contact",
                    ),
                ),
            ],
            options={
                "db_table": "contact_tags",
                "constraints": [
                    models.UniqueConstraint(
                        models.F("contact"),
                        django.db.models.functions.text.Lower("name"),
                        name="uniq_contact_tags_contact_name",
                    )
                ],
            },
        ),
        migrations.RunSQL(ATTACH_TRIGGERS, reverse_sql=DETACH_TRIGGERS),
    ]
