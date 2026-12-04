"""Give the Admin and Staff preset Roles `core:contact.read_sensitive`.

Staff read Sensitive notes through the Staff preset, as the architecture overview's sample
access shows. A Role an Admin cloned earlier keeps its Permissions; the Admin adds this one
by hand where they want it.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

READ_SENSITIVE = "core:contact.read_sensitive"
PRESETS_THAT_READ_SENSITIVE = ["Admin", "Staff"]


def add_to_presets(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    role_model = apps.get_model("core", "Role")
    for role in role_model.objects.filter(is_preset=True, name__in=PRESETS_THAT_READ_SENSITIVE):
        role.permissions = sorted({*role.permissions, READ_SENSITIVE})
        role.save()


def remove_from_presets(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    role_model = apps.get_model("core", "Role")
    for role in role_model.objects.filter(is_preset=True, name__in=PRESETS_THAT_READ_SENSITIVE):
        role.permissions = [name for name in role.permissions if name != READ_SENSITIVE]
        role.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0007_notes")]

    operations = [migrations.RunPython(add_to_presets, reverse_code=remove_from_presets)]
