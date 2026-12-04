"""Widgets may belong to a Contact, so a merge has plugin records to move."""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0015_contact_merges"),
        ("widgets", "0001_widgets"),
    ]

    operations = [
        migrations.AddField(
            model_name="widget",
            name="contact",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="core.contact",
            ),
        ),
    ]
