"""The Contact page layout: the `layout_sections` table, and a starting layout for each kind.

Changes to `layout_sections` are audited like changes to custom fields (ADR 0007). The
starting layout shows what the Contact page showed before layouts existed: the core fields
in one "Details" section, then the notes, the tags, and the Relationships. The item names
below are a snapshot for this migration, so the migration means the same thing forever.
"""

from __future__ import annotations

from django.apps.registry import Apps
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

ATTACH_TO_LAYOUT_SECTIONS = """
CREATE TRIGGER layout_sections_audit
AFTER INSERT OR UPDATE OR DELETE ON layout_sections
FOR EACH ROW EXECUTE FUNCTION audit_row_change('layout_section');

CREATE TRIGGER layout_sections_refuse_truncate
BEFORE TRUNCATE ON layout_sections
FOR EACH STATEMENT EXECUTE FUNCTION refuse_truncate();
"""

DETACH_FROM_LAYOUT_SECTIONS = (
    "DROP TRIGGER layout_sections_refuse_truncate ON layout_sections;"
    " DROP TRIGGER layout_sections_audit ON layout_sections;"
)

STARTING_SECTIONS = [
    (
        "Details",
        [
            "kind",
            "form_of_address",
            "preferred_name",
            "preferred_contact_method",
            "email",
            "phone",
            "street_address",
            "city",
            "state",
            "postal_code",
        ],
    ),
    ("Notes", ["notes"]),
    ("Tags", ["tags"]),
    ("Relationships", ["relationships"]),
]
CONTACT_KINDS = ["person", "organization"]


def add_starting_layouts(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    section_model = apps.get_model("core", "LayoutSection")
    for kind in CONTACT_KINDS:
        for position, (title, item_names) in enumerate(STARTING_SECTIONS):
            section_model.objects.create(
                contact_kind=kind, position=position, title=title, item_names=item_names
            )


def remove_layouts(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    apps.get_model("core", "LayoutSection").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0015_custom_fields")]

    operations = [
        migrations.CreateModel(
            name="LayoutSection",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "contact_kind",
                    models.CharField(
                        choices=[("person", "Person"), ("organization", "Organization")],
                        max_length=20,
                    ),
                ),
                ("position", models.PositiveIntegerField()),
                ("title", models.CharField(max_length=100)),
                (
                    "item_names",
                    ArrayField(
                        base_field=models.CharField(max_length=100),
                        blank=True,
                        default=list,
                        size=None,
                    ),
                ),
            ],
            options={
                "db_table": "layout_sections",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("contact_kind", "position"),
                        name="uniq_layout_sections_kind_position",
                    )
                ],
            },
        ),
        migrations.RunSQL(ATTACH_TO_LAYOUT_SECTIONS, reverse_sql=DETACH_FROM_LAYOUT_SECTIONS),
        migrations.RunPython(add_starting_layouts, reverse_code=remove_layouts),
    ]
