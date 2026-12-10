"""The Key figures row of the Contact page: the `key_figure_rows` table.

Changes to `key_figure_rows` are audited like changes to `layout_sections` (ADR 0007). No
Key figures are placed to start with, so the table starts empty and the row does not show.
"""

from __future__ import annotations

from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

ATTACH_TO_KEY_FIGURE_ROWS = """
CREATE TRIGGER key_figure_rows_audit
AFTER INSERT OR UPDATE OR DELETE ON key_figure_rows
FOR EACH ROW EXECUTE FUNCTION audit_row_change('key_figure_row');

CREATE TRIGGER key_figure_rows_refuse_truncate
BEFORE TRUNCATE ON key_figure_rows
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_FROM_KEY_FIGURE_ROWS = (
    "DROP TRIGGER key_figure_rows_refuse_truncate ON key_figure_rows;"
    " DROP TRIGGER key_figure_rows_audit ON key_figure_rows;"
)


class Migration(migrations.Migration):
    dependencies = [("core", "0025_confirmed_imports")]

    operations = [
        migrations.CreateModel(
            name="KeyFigureRow",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "contact_kind",
                    models.CharField(
                        choices=[("person", "Person"), ("organization", "Organization")],
                        max_length=20,
                        unique=True,
                    ),
                ),
                (
                    "item_names",
                    ArrayField(
                        base_field=models.CharField(max_length=100),
                        blank=True,
                        default=list,
                        size=None,
                    ),
                ),
            ],
            options={"db_table": "key_figure_rows"},
        ),
        migrations.RunSQL(ATTACH_TO_KEY_FIGURE_ROWS, reverse_sql=DETACH_FROM_KEY_FIGURE_ROWS),
    ]
