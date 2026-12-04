"""Add Invitations and the Role setting that requires two-step sign-in.

Invitations change who can get an account, so the audit triggers of ADR 0007 cover them like
the other access tables. The trigger SQL comes from migration 0005, its one home.
"""

from __future__ import annotations

from importlib import import_module

from django.db import migrations, models

audit_roles_and_groups = import_module("patron.core.migrations.0005_audit_roles_and_groups")


class Migration(migrations.Migration):
    dependencies = [("core", "0009_sensitive_fields")]

    operations = [
        migrations.CreateModel(
            name="Invitation",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("email", models.EmailField(max_length=254, unique=True)),
                ("token_hash", models.CharField(max_length=64, unique=True)),
                ("invited_at", models.DateTimeField()),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={"db_table": "invitations"},
        ),
        migrations.RunSQL(
            audit_roles_and_groups.attach_triggers("invitations", "invitation"),
            reverse_sql=audit_roles_and_groups.detach_triggers("invitations"),
        ),
        migrations.AddField(
            model_name="role",
            name="requires_two_step",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Users who hold this Role must set up two-step sign-in before they continue."
                ),
            ),
        ),
    ]
