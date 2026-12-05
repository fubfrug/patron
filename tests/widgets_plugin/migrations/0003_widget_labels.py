"""Widget labels, which protect their link to a widget."""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("widgets", "0002_widget_contact"),
    ]

    operations = [
        migrations.CreateModel(
            name="WidgetLabel",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("text", models.CharField(max_length=100)),
                (
                    "widget",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="widgets.widget",
                    ),
                ),
            ],
            options={
                "db_table": "widget_labels",
            },
        ),
    ]
