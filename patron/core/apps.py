"""Django app configuration for the CRM core."""

from __future__ import annotations

import os

from django.apps import AppConfig
from django.core.exceptions import ImproperlyConfigured


class CoreConfig(AppConfig):
    """The CRM core app. Its label `core` names its migrations."""

    name = "patron.core"
    label = "core"

    def ready(self) -> None:
        """Refuse to start with broken OIDC settings, so the error shows at once."""
        from patron.core.oidc_provider import provider_settings

        try:
            provider_settings(os.environ)
        except ValueError as error:
            raise ImproperlyConfigured(str(error)) from error
