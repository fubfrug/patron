"""`refuse_delete()`: the trigger function that keeps a plugin table's rows from being deleted.

A plugin attaches it with `refuse_delete_trigger` (see `patron/core/plugin_audit.py`) to a
table whose rows are a record that must outlive every mistake, such as Donations. Each trigger
passes its own refusal message as the first argument.

Removing a plugin is the one sanctioned way such rows go. The removal sets the
transaction-local setting `patron.removing_plugin`, and the function lets those deletes through.
"""

from __future__ import annotations

from django.db import migrations

CREATE_REFUSE_DELETE_FUNCTION = """
CREATE FUNCTION refuse_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('patron.removing_plugin', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION '%', TG_ARGV[0];
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0026_key_figure_rows")]

    operations = [
        migrations.RunSQL(
            CREATE_REFUSE_DELETE_FUNCTION, reverse_sql="DROP FUNCTION refuse_delete();"
        ),
    ]
