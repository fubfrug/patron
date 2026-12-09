"""Django app configuration for the widgets test plugin."""

from __future__ import annotations

from django.apps import AppConfig


class WidgetsConfig(AppConfig):
    """Installed only by `tests.settings`, through plugin discovery."""

    name = "tests.widgets_plugin"
    label = "widgets"

    def ready(self) -> None:
        # Imported here: the plugin's modules use models, which Django loads before `ready()`.
        from patron.core.plugin_handlers import register_erase_handler, register_merge_handler
        from tests.widgets_plugin.widgets import keep_widgets, move_widgets

        register_merge_handler("widgets", move_widgets)
        register_erase_handler("widgets", keep_widgets)
