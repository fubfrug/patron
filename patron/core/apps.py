"""Django app configuration for the CRM core."""

from __future__ import annotations

from django.apps import AppConfig


class CoreConfig(AppConfig):
    """The CRM core app. Its label `core` names its migrations."""

    name = "patron.core"
    label = "core"
