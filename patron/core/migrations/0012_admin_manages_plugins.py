"""Add `core:plugin.manage` to the Admin preset Role, so Admins can manage plugins.

A preset Role is a read-only template, so a release changes it with a migration like this
one. The Permission name is a snapshot, not a reference to the live catalogue.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

PLUGIN_MANAGE = "core:plugin.manage"


def grant(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    admin = apps.get_model("core", "Role").objects.get(name="Admin", is_preset=True)
    admin.permissions = sorted({*admin.permissions, PLUGIN_MANAGE})
    admin.save()


def revoke(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    admin = apps.get_model("core", "Role").objects.get(name="Admin", is_preset=True)
    admin.permissions = [name for name in admin.permissions if name != PLUGIN_MANAGE]
    admin.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0011_plugins_and_notices")]

    operations = [migrations.RunPython(grant, reverse_code=revoke)]
