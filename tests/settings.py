"""Test settings: Patron's settings, the test-only `migration_writer` app, and in-memory email."""

from __future__ import annotations

from patron.settings import *  # noqa: F403
from patron.settings import INSTALLED_APPS

INSTALLED_APPS = [*INSTALLED_APPS, "tests.migration_writer"]

# Tests keep sent email in `django.core.mail.outbox` instead of sending it.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
