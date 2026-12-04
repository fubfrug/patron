"""Django app configuration for the test-only migration writer."""

from __future__ import annotations

from django.apps import AppConfig


class MigrationWriterConfig(AppConfig):
    """Installed only by `tests.settings`."""

    name = "tests.migration_writer"
