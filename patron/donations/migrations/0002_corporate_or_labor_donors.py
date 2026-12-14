"""The `donations_corporate_or_labor_donors` table, with the core's audit trigger attached."""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models

from patron.plugin_contract import attach_audit_trigger


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0026_key_figure_rows"),
        ("donations", "0001_donations"),
    ]

    operations = [
        migrations.CreateModel(
            name="CorporateOrLaborDonor",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "donor",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
            ],
            options={"db_table": "donations_corporate_or_labor_donors"},
        ),
        attach_audit_trigger(
            "donations_corporate_or_labor_donors", "corporate_or_labor_donor", "donor_id"
        ),
    ]
