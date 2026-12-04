"""Add `core:contact.import` to the Admin preset Role, so Admins can import CSV files.

A preset Role is a read-only template, so a release changes it with a migration like this
one. The Permission name is a snapshot, not a reference to the live catalogue. A Role an
Admin cloned earlier keeps its Permissions; the Admin adds this one by hand where they want it.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

CONTACT_IMPORT = "core:contact.import"


def grant(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    admin = apps.get_model("core", "Role").objects.get(name="Admin", is_preset=True)
    admin.permissions = sorted({*admin.permissions, CONTACT_IMPORT})
    admin.save()


def revoke(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    admin = apps.get_model("core", "Role").objects.get(name="Admin", is_preset=True)
    admin.permissions = [name for name in admin.permissions if name != CONTACT_IMPORT]
    admin.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0021_contact_match_keys")]

    operations = [migrations.RunPython(grant, reverse_code=revoke)]
