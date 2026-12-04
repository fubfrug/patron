"""Django app configuration for the CRM core."""

from __future__ import annotations

from django.apps import AppConfig
from django.db.models.signals import post_migrate, pre_migrate

from patron.core.audit_actor import end_migrations_as_system_actor, start_migrations_as_system_actor


class CoreConfig(AppConfig):
    """The CRM core app. Its label `core` names its migrations."""

    name = "patron.core"
    label = "core"

    def ready(self) -> None:
        pre_migrate.connect(start_migrations_as_system_actor, sender=self)
        post_migrate.connect(end_migrations_as_system_actor, sender=self)
