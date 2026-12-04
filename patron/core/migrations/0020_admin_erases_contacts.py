"""Add `core:contact.erase` to the Admin preset Role, so Admins can honor erasure requests.

Staff do not get it through their preset, because an erasure cannot be undone. An Admin grants
it to the staff who handle requests to be forgotten. The Permission name is a snapshot, not a
reference to the live catalogue.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

CONTACT_ERASE = "core:contact.erase"


def grant(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    admin = apps.get_model("core", "Role").objects.get(name="Admin", is_preset=True)
    admin.permissions = sorted({*admin.permissions, CONTACT_ERASE})
    admin.save()


def revoke(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    admin = apps.get_model("core", "Role").objects.get(name="Admin", is_preset=True)
    admin.permissions = [name for name in admin.permissions if name != CONTACT_ERASE]
    admin.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0019_external_account_requires_two_step")]

    operations = [migrations.RunPython(grant, reverse_code=revoke)]
