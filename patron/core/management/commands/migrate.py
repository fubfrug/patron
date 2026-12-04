"""Django's `migrate`, run as the named system actor so migrations can write audited tables."""

from __future__ import annotations

from django.core.management.commands import migrate

from patron.core.audit_actor import migrations_as_system_actor


class Command(migrate.Command):
    """Replaces Django's `migrate`. The audit rows of its writes name the system actor."""

    def handle(self, *args: object, **options: object) -> None:
        with migrations_as_system_actor(str(options["database"])):
            super().handle(*args, **options)
