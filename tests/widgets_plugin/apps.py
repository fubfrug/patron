"""Django app configuration for the widgets test plugin."""

from __future__ import annotations

from django.apps import AppConfig


class WidgetsConfig(AppConfig):
    """Installed only by `tests.settings`, through plugin discovery."""

    name = "tests.widgets_plugin"
    label = "widgets"
