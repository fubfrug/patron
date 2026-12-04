"""Test settings: Patron's settings plus the test-only `migration_writer` app."""

from __future__ import annotations

from patron.settings import *  # noqa: F403
from patron.settings import INSTALLED_APPS

INSTALLED_APPS = [*INSTALLED_APPS, "tests.migration_writer"]
