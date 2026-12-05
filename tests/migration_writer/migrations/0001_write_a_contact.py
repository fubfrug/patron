"""Write one Contact during `migrate`, with no actor of its own."""

from __future__ import annotations

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

from tests.migration_writer import MIGRATION_CONTACT_ID


def write_a_contact(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    contact_model = apps.get_model("core", "Contact")
    contact_model.objects.create(
        id=MIGRATION_CONTACT_ID, kind="person", name="Written by a migration"
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0003_protect_audit_entries")]

    operations = [migrations.RunPython(write_a_contact)]
