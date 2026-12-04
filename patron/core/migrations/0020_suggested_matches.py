"""Suggested matches, audited by the triggers of ADR 0007.

The audit rows use the event noun `suggested_match` and carry the id of the Contact that
`find_or_suggest` created.
"""

from __future__ import annotations

import django.db.models.deletion
import django.db.models.functions.comparison
import django.utils.timezone
from django.db import migrations, models

ATTACH_TRIGGERS = """
CREATE TRIGGER suggested_matches_audit
AFTER INSERT OR UPDATE OR DELETE ON suggested_matches
FOR EACH ROW EXECUTE FUNCTION audit_row_change('suggested_match', 'contact_id');

CREATE TRIGGER suggested_matches_refuse_truncate
BEFORE TRUNCATE ON suggested_matches
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_TRIGGERS = """
DROP TRIGGER suggested_matches_refuse_truncate ON suggested_matches;
DROP TRIGGER suggested_matches_audit ON suggested_matches;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0019_external_account_requires_two_step"),
    ]

    operations = [
        migrations.CreateModel(
            name="SuggestedMatch",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "reason",
                    models.CharField(
                        choices=[
                            ("email", "Same email"),
                            ("name_and_zip", "Same name and ZIP"),
                            ("phone", "Same phone"),
                        ],
                        max_length=20,
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[("pending", "Waiting for staff"), ("rejected", "Rejected")],
                        default="pending",
                        max_length=20,
                    ),
                ),
                ("suggested_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
                (
                    "matched_contact",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
            ],
            options={
                "db_table": "suggested_matches",
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.comparison.Least("contact", "matched_contact"),
                        django.db.models.functions.comparison.Greatest(
                            "contact", "matched_contact"
                        ),
                        name="uniq_suggested_matches_pair",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("contact", models.F("matched_contact")), _negated=True),
                        name="suggested_matches_not_to_self",
                    ),
                ],
            },
        ),
        migrations.RunSQL(ATTACH_TRIGGERS, reverse_sql=DETACH_TRIGGERS),
    ]
