"""Ship the core's preset Roles, and an Admins Group that holds the Admin preset.

A preset Role is a read-only template (ADR 0005). A release that changes a preset adds a
migration that updates it; an Admin's clones stay as they are. The Permission names below are
a snapshot for this migration, not a reference to the live catalogue, so the migration means
the same thing forever.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

PRESET_ROLES = {
    "Admin": ["core:contact.read", "core:contact.write", "core:access.manage"],
    "Staff": ["core:contact.read", "core:contact.write"],
}
ADMINS_GROUP = "Admins"


def add_presets(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    role_model = apps.get_model("core", "Role")
    group_model = apps.get_model("core", "Group")
    for name, permissions in PRESET_ROLES.items():
        role_model.objects.create(name=name, permissions=permissions, is_preset=True)
    admins = group_model.objects.create(name=ADMINS_GROUP)
    admins.roles.add(role_model.objects.get(name="Admin"))


def remove_presets(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model("core", "Group").objects.filter(name=ADMINS_GROUP).delete()
    apps.get_model("core", "Role").objects.filter(name__in=PRESET_ROLES).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0005_audit_roles_and_groups")]

    operations = [migrations.RunPython(add_presets, reverse_code=remove_presets)]
