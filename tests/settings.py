"""Test settings: Patron's settings, the test-only `migration_writer` app, in-memory email, the
plugins Patron ships, and the widgets plugin.

The widgets plugin is a small third-party Feature plugin that the plugin lifecycle tests run
against. It is discovered from an entry point, and loaded as if an Admin had installed it, so
its table exists in the test database.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint

from patron.core.plugin_discovery import (
    ENTRY_POINT_GROUP,
    SHIPPED_PLUGINS,
    discover_plugins,
    feature_plugin_apps,
)
from patron.settings import *  # noqa: F403
from patron.settings import CORE_APPS

WIDGETS_ENTRY_POINT = EntryPoint(
    name="widgets", value="tests.widgets_plugin", group=ENTRY_POINT_GROUP
)

PATRON_PLUGINS = discover_plugins([*SHIPPED_PLUGINS, WIDGETS_ENTRY_POINT])
INSTALLED_APPS = [
    *CORE_APPS,
    *feature_plugin_apps(PATRON_PLUGINS, {"widgets"}),
    "tests.migration_writer",
]

# Tests keep sent email in `django.core.mail.outbox` instead of sending it.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
