"""Widget shelves, which cascade to widgets, and labels that refine a parent label."""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("widgets", "0003_widget_labels"),
    ]

    operations = [
        migrations.CreateModel(
            name="WidgetShelf",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=100)),
            ],
            options={
                "db_table": "widget_shelves",
            },
        ),
        migrations.AddField(
            model_name="widgetlabel",
            name="parent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="widgets.widgetlabel",
            ),
        ),
        migrations.AddField(
            model_name="widget",
            name="shelf",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="widgets.widgetshelf",
            ),
        ),
    ]
