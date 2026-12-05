"""Roles and Groups (ADR 0005): a Role holds Permissions, a Group holds Roles and members."""

from __future__ import annotations

import django.contrib.postgres.fields
from django.conf import settings
from django.db import migrations, models

import patron.core.permissions


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_protect_audit_entries"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Role",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                (
                    "permissions",
                    django.contrib.postgres.fields.ArrayField(
                        base_field=models.CharField(max_length=100),
                        blank=True,
                        default=list,
                        size=None,
                        validators=[patron.core.permissions.refuse_unknown_permissions],
                    ),
                ),
                ("is_preset", models.BooleanField(default=False)),
            ],
            options={
                "db_table": "roles",
            },
        ),
        migrations.CreateModel(
            name="Group",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                (
                    "members",
                    models.ManyToManyField(
                        blank=True,
                        db_table="group_members",
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "roles",
                    models.ManyToManyField(
                        blank=True, db_table="group_roles", related_name="groups", to="core.role"
                    ),
                ),
            ],
            options={
                "db_table": "groups",
            },
        ),
    ]
