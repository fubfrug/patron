"""Custom fields: the `custom_fields` table, and `contacts.custom_values` for their values.

Changes to `custom_fields` are audited like changes to Sensitive fields (ADR 0007). Its rows
hold no Contact id. A Contact's custom values are a column of `contacts`, so the Contact's
own audit trigger already records each change to them.
"""

from __future__ import annotations

from django.core import validators
from django.db import migrations, models

ATTACH_TO_CUSTOM_FIELDS = """
CREATE TRIGGER custom_fields_audit
AFTER INSERT OR UPDATE OR DELETE ON custom_fields
FOR EACH ROW EXECUTE FUNCTION audit_row_change('custom_field');

CREATE TRIGGER custom_fields_refuse_truncate
BEFORE TRUNCATE ON custom_fields
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_FROM_CUSTOM_FIELDS = (
    "DROP TRIGGER custom_fields_refuse_truncate ON custom_fields;"
    " DROP TRIGGER custom_fields_audit ON custom_fields;"
)


class Migration(migrations.Migration):
    dependencies = [("core", "0015_external_accounts_and_directory_groups")]

    operations = [
        migrations.CreateModel(
            name="CustomField",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "name",
                    models.CharField(
                        max_length=100,
                        unique=True,
                        validators=[
                            validators.RegexValidator(
                                "^[a-z][a-z0-9_]*$",
                                "Use lowercase letters, digits, and underscores,"
                                " starting with a letter.",
                            )
                        ],
                    ),
                ),
                ("label", models.CharField(max_length=100)),
            ],
            options={"db_table": "custom_fields"},
        ),
        migrations.RunSQL(ATTACH_TO_CUSTOM_FIELDS, reverse_sql=DETACH_FROM_CUSTOM_FIELDS),
        migrations.AddField(
            model_name="contact",
            name="custom_values",
            field=models.JSONField(
                blank=True,
                default=dict,
                db_default=models.Value({}, output_field=models.JSONField()),
                help_text="Each custom field's value, keyed by its name.",
            ),
        ),
    ]
