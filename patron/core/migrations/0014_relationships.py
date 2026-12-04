"""Relationships between Contacts, audited by the triggers of ADR 0007.

The audit rows use the event noun `relationship` and carry the id of the Contact the
Relationship starts from.
"""

from __future__ import annotations

import django.db.models.deletion
import django.db.models.functions.comparison
from django.db import migrations, models

ATTACH_TRIGGERS = """
CREATE TRIGGER relationships_audit
AFTER INSERT OR UPDATE OR DELETE ON relationships
FOR EACH ROW EXECUTE FUNCTION audit_row_change('relationship', 'contact_id');

CREATE TRIGGER relationships_refuse_truncate
BEFORE TRUNCATE ON relationships
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_TRIGGERS = """
DROP TRIGGER relationships_refuse_truncate ON relationships;
DROP TRIGGER relationships_audit ON relationships;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0013_contact_tags"),
    ]

    operations = [
        migrations.CreateModel(
            name="Relationship",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("spouse", "Spouse"),
                            ("employer", "Employer"),
                            ("household", "Household member"),
                        ],
                        max_length=20,
                    ),
                ),
                (
                    "contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
                (
                    "related_contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
            ],
            options={
                "db_table": "relationships",
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.comparison.Least("contact", "related_contact"),
                        django.db.models.functions.comparison.Greatest(
                            "contact", "related_contact"
                        ),
                        models.F("kind"),
                        name="uniq_relationships_pair_kind",
                        violation_error_message="These Contacts already have this relationship.",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("contact", models.F("related_contact")), _negated=True),
                        name="relationships_not_to_self",
                        violation_error_message="A Contact cannot have a relationship with itself.",
                    ),
                ],
            },
        ),
        migrations.RunSQL(ATTACH_TRIGGERS, reverse_sql=DETACH_TRIGGERS),
    ]
