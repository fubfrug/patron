"""Confirmed imports, so each CSV dry run imports at most once.

The table gets the audit triggers of ADR 0007, like every core table.
"""

from __future__ import annotations

from django.db import migrations, models

ATTACH_TRIGGERS = """
CREATE TRIGGER confirmed_imports_audit
AFTER INSERT OR UPDATE OR DELETE ON confirmed_imports
FOR EACH ROW EXECUTE FUNCTION audit_row_change('confirmed_import');

CREATE TRIGGER confirmed_imports_refuse_truncate
BEFORE TRUNCATE ON confirmed_imports
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_TRIGGERS = """
DROP TRIGGER confirmed_imports_refuse_truncate ON confirmed_imports;
DROP TRIGGER confirmed_imports_audit ON confirmed_imports;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0024_admin_imports_contacts")]

    operations = [
        migrations.CreateModel(
            name="ConfirmedImport",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("dry_run_token", models.CharField(max_length=100, unique=True)),
            ],
            options={"db_table": "confirmed_imports"},
        ),
        migrations.RunSQL(ATTACH_TRIGGERS, reverse_sql=DETACH_TRIGGERS),
    ]
