"""The `donations` table, with the core's audit trigger attached (ADR 0007)."""

from __future__ import annotations

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from patron.plugin_contract import attach_audit_trigger


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("core", "0026_key_figure_rows"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Donation",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("date_accepted", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                (
                    "payment_method",
                    models.CharField(
                        choices=[("check", "Check"), ("cash", "Cash")],
                        error_messages={
                            "invalid_choice": "Choose a Payment method of check or cash."
                        },
                        max_length=20,
                    ),
                ),
                ("check_number", models.CharField(blank=True, max_length=30)),
                (
                    "donor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.contact",
                    ),
                ),
                (
                    "entered_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "donations",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("amount__gt", 0)),
                        name="donation_amount_more_than_zero",
                        violation_error_message="Enter an amount more than zero.",
                    )
                ],
            },
        ),
        attach_audit_trigger("donations", "donation", "donor_id"),
    ]
