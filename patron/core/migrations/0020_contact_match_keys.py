"""Expression indexes on the keys matching compares, from `patron.core.contact_keys`."""

from __future__ import annotations

import django.db.models.functions.comparison
import django.db.models.functions.text
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0019_suggested_matches"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="contact",
            index=models.Index(
                django.db.models.functions.comparison.NullIf(
                    django.db.models.functions.text.Lower(
                        django.db.models.functions.text.Trim(models.F("email"))
                    ),
                    models.Value(""),
                ),
                name="idx_contacts_email_key",
            ),
        ),
        migrations.AddIndex(
            model_name="contact",
            index=models.Index(
                django.db.models.functions.comparison.NullIf(
                    django.db.models.functions.text.Lower(
                        django.db.models.functions.text.Trim(
                            models.Func(
                                models.F("name"),
                                models.Value("\\s+"),
                                models.Value(" "),
                                models.Value("g"),
                                function="regexp_replace",
                            )
                        )
                    ),
                    models.Value(""),
                ),
                models.Func(
                    models.Func(
                        models.F("postal_code"),
                        models.Value("\\D"),
                        models.Value(""),
                        models.Value("g"),
                        function="regexp_replace",
                    ),
                    models.Value("^\\d{5}"),
                    function="substring",
                ),
                name="idx_contacts_name_zip_key",
            ),
        ),
        migrations.AddIndex(
            model_name="contact",
            index=models.Index(
                models.Func(
                    models.Func(
                        models.F("phone"),
                        models.Value("\\D"),
                        models.Value(""),
                        models.Value("g"),
                        function="regexp_replace",
                    ),
                    models.Value("\\d{7,10}$"),
                    function="substring",
                ),
                name="idx_contacts_phone_key",
            ),
        ),
    ]
