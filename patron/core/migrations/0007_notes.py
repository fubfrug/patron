"""Notes about Contacts, audited by the triggers of ADR 0007.

Each audit row carries the note's Contact id, so a note shows in that Contact's history.
"""

from __future__ import annotations

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

ATTACH_TO_NOTES = """
CREATE TRIGGER notes_audit
AFTER INSERT OR UPDATE OR DELETE ON notes
FOR EACH ROW EXECUTE FUNCTION audit_row_change('note', 'contact_id');

CREATE TRIGGER notes_refuse_truncate
BEFORE TRUNCATE ON notes
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_FROM_NOTES = (
    "DROP TRIGGER notes_refuse_truncate ON notes; DROP TRIGGER notes_audit ON notes;"
)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0006_preset_roles"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Note",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("written_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("text", models.TextField()),
                ("is_sensitive", models.BooleanField(default=False)),
                (
                    "author",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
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
                "db_table": "notes",
                "indexes": [
                    models.Index(
                        fields=["contact", "-written_at"], name="idx_notes_contact_written"
                    )
                ],
            },
        ),
        migrations.RunSQL(ATTACH_TO_NOTES, reverse_sql=DETACH_FROM_NOTES),
    ]
