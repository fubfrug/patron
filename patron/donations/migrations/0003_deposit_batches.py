"""The `donation_deposit_batches` table, audited, and each Donation's Deposit batch."""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models

from patron.plugin_contract import attach_audit_trigger


class Migration(migrations.Migration):
    dependencies = [
        ("donations", "0002_corporate_or_labor_donors"),
    ]

    operations = [
        migrations.CreateModel(
            name="DepositBatch",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("deposit_date", models.DateField()),
            ],
            options={
                "db_table": "donation_deposit_batches",
            },
        ),
        # A Deposit batch belongs to no one Contact, so its audit rows name none.
        attach_audit_trigger("donation_deposit_batches", "deposit_batch"),
        migrations.AddField(
            model_name="donation",
            name="deposit_batch",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="donations",
                to="donations.depositbatch",
            ),
        ),
    ]
