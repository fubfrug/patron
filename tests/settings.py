"""Test settings: Patron's settings, the test-only `migration_writer` app, and the widgets plugin.

The widgets plugin is a small Feature plugin that the plugin lifecycle tests run against. It is
discovered the way an installed plugin is, from an entry point.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint

from patron.core.plugin_discovery import ENTRY_POINT_GROUP, discover_plugins, feature_plugin_apps
from patron.settings import *  # noqa: F403
from patron.settings import CORE_APPS

WIDGETS_ENTRY_POINT = EntryPoint(
    name="widgets", value="tests.widgets_plugin", group=ENTRY_POINT_GROUP
)

PATRON_PLUGINS = discover_plugins([WIDGETS_ENTRY_POINT])
INSTALLED_APPS = [*CORE_APPS, *feature_plugin_apps(PATRON_PLUGINS), "tests.migration_writer"]
