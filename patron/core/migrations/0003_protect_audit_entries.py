"""Make the audit trail append-only: only the audit trigger may write to `audit_entries`.

The audit trigger appends from inside a trigger on the audited table, so its insert runs at
trigger depth 2. A direct insert, update, delete, or `TRUNCATE` runs at depth 1 and is
refused, even when an audit actor is set.
"""

from __future__ import annotations

from django.db import migrations

PROTECT_AUDIT_ENTRIES = """
CREATE FUNCTION protect_audit_entries() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' AND pg_trigger_depth() > 1 THEN
        RETURN NULL;
    END IF;
    RAISE EXCEPTION 'Refused % on audit_entries. Only the audit trigger writes the audit trail.',
        TG_OP;
END;
$$;

CREATE TRIGGER audit_entries_protect
BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON audit_entries
FOR EACH STATEMENT EXECUTE FUNCTION protect_audit_entries();
"""

UNPROTECT_AUDIT_ENTRIES = """
DROP TRIGGER audit_entries_protect ON audit_entries;
DROP FUNCTION protect_audit_entries();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0002_audit_trigger")]

    operations = [migrations.RunSQL(PROTECT_AUDIT_ENTRIES, reverse_sql=UNPROTECT_AUDIT_ENTRIES)]
