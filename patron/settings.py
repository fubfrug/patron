"""Django settings for Patron, read from environment variables.

`PATRON_SECRET_KEY` and `PATRON_DB_PASSWORD` have no default, so a deployment can't start with
a guessable value. Docker Compose supplies development values for both.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg

from patron.core.plugin_discovery import (
    discover_plugins,
    feature_plugin_apps,
    installed_plugin_names,
)

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["PATRON_SECRET_KEY"]
DEBUG = os.environ.get("PATRON_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = os.environ.get("PATRON_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")


MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "patron.urls"
WSGI_APPLICATION = "patron.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "patron" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
            ],
        },
    },
]

# ADR 0007 ties the audit trail to PostgreSQL triggers, so there is no other database backend.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("PATRON_DB_HOST", "localhost"),
        "PORT": os.environ.get("PATRON_DB_PORT", "5432"),
        "NAME": "patron",
        "USER": "patron",
        "PASSWORD": os.environ["PATRON_DB_PASSWORD"],
    }
}

# Every plugin found by entry point, accepted or refused.
PATRON_PLUGINS = discover_plugins()


def _installed_plugin_names() -> frozenset[str]:
    """Read the installed plugins straight from PostgreSQL: Django's ORM is not ready yet.

    If the database is unreachable, startup fails here rather than run without its plugins.
    """
    database = DATABASES["default"]
    with (
        psycopg.connect(
            host=database["HOST"],
            port=database["PORT"],
            dbname=database["NAME"],
            user=database["USER"],
            password=database["PASSWORD"],
        ) as connection,
        connection.cursor() as cursor,
    ):
        return installed_plugin_names(cursor)


CORE_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "patron.core",
]
# A third-party Feature plugin's code loads only after an Admin installs it and accepts the
# full-access warning. The core still checks that a plugin is enabled before it grants any of
# the plugin's Permissions.
INSTALLED_APPS = [*CORE_APPS, *feature_plugin_apps(PATRON_PLUGINS, _installed_plugin_names())]

LOGIN_REDIRECT_URL = "/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TIME_ZONE = "UTC"
