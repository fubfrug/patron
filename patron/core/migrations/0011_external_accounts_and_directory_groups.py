"""Add directory sign-in: Groups that map directory groups, and external accounts.

External accounts decide who can sign in, so the audit triggers of ADR 0007 cover them like
the other access tables. The trigger SQL comes from migration 0005, its one home.
"""

from __future__ import annotations

from importlib import import_module

import django.contrib.postgres.fields
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

audit_roles_and_groups = import_module("patron.core.migrations.0005_audit_roles_and_groups")


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0010_invitations_and_two_step_roles"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="group",
            name="directory_groups",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.CharField(max_length=200),
                blank=True,
                default=list,
                help_text="The directory groups whose members belong to this Group.",
                size=None,
            ),
        ),
        migrations.CreateModel(
            name="ExternalAccount",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("issuer", models.CharField(max_length=500)),
                ("subject", models.CharField(max_length=255)),
                ("admitted_by_invitation", models.BooleanField()),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "external_accounts",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("issuer", "subject"), name="unique_external_account_identity"
                    )
                ],
            },
        ),
        migrations.RunSQL(
            audit_roles_and_groups.attach_triggers("external_accounts", "external_account"),
            reverse_sql=audit_roles_and_groups.detach_triggers("external_accounts"),
        ),
    ]
