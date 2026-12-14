"""Django's `migrate`, run as the named system actor so migrations can write audited tables.

It then refuses to finish while a plugin's audited table has no audit trigger (ADR 0007).
"""

from __future__ import annotations

from django.core.management import CommandError
from django.core.management.commands import migrate

from patron.core.audit_actor import migrations_as_system_actor
from patron.core.plugin_audit import missing_audit_triggers


class Command(migrate.Command):
    """Replaces Django's `migrate`. The audit rows of its writes name the system actor."""

    def handle(self, *args: object, **options: object) -> None:
        with migrations_as_system_actor(str(options["database"])):
            super().handle(*args, **options)
        missing = missing_audit_triggers()
        if missing:
            raise CommandError(
                f"These audited plugin tables have no audit trigger: {', '.join(missing)}."
                " Attach one in the plugin's migration with attach_audit_trigger."
            )
