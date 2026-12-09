"""The `sensitive_fields` table, which names each Contact field an Admin marked Sensitive.

Changes to it are audited like changes to Roles (ADR 0007). Its rows hold no Contact id.
"""

from __future__ import annotations

from django.db import migrations, models

ATTACH_TO_SENSITIVE_FIELDS = """
CREATE TRIGGER sensitive_fields_audit
AFTER INSERT OR UPDATE OR DELETE ON sensitive_fields
FOR EACH ROW EXECUTE FUNCTION audit_row_change('sensitive_field');

CREATE TRIGGER sensitive_fields_refuse_truncate
BEFORE TRUNCATE ON sensitive_fields
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_FROM_SENSITIVE_FIELDS = (
    "DROP TRIGGER sensitive_fields_refuse_truncate ON sensitive_fields;"
    " DROP TRIGGER sensitive_fields_audit ON sensitive_fields;"
)


class Migration(migrations.Migration):
    dependencies = [("core", "0008_sensitive_permission_in_presets")]

    operations = [
        migrations.CreateModel(
            name="SensitiveField",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("field_name", models.CharField(max_length=100, unique=True)),
            ],
            options={"db_table": "sensitive_fields"},
        ),
        migrations.RunSQL(ATTACH_TO_SENSITIVE_FIELDS, reverse_sql=DETACH_FROM_SENSITIVE_FIELDS),
    ]
