"""Record whether a directory requires two-step sign-in for an external account."""

from __future__ import annotations

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0015_external_accounts_and_directory_groups"),
    ]

    operations = [
        migrations.AddField(
            model_name="externalaccount",
            name="requires_two_step",
            field=models.BooleanField(default=False),
        ),
    ]
