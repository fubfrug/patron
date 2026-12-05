"""Django settings for Patron, read from environment variables.

`PATRON_SECRET_KEY` and `PATRON_DB_PASSWORD` have no default, so a deployment can't start with
a guessable value. Docker Compose supplies development values for both.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg

from patron.core.environment_values import environment_flag
from patron.core.ldap_settings import ldap_settings
from patron.core.oidc_settings import provider_settings
from patron.core.plugin_discovery import (
    discover_plugins,
    feature_plugin_apps,
    installed_plugin_names,
)

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["PATRON_SECRET_KEY"]
DEBUG = environment_flag(os.environ, "PATRON_DEBUG")
ALLOWED_HOSTS = os.environ.get("PATRON_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")


MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves the static files, such as the stylesheet, from gunicorn in every environment.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "patron.core.two_step_middleware.TwoStepMiddleware",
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
                "patron.core.site_navigation.navigation",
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
    "django.contrib.staticfiles",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "patron.core",
]
# A third-party Feature plugin's code loads only after an Admin installs it and accepts the
# full-access warning. The core still checks that a plugin is enabled before it grants any of
# the plugin's Permissions.
INSTALLED_APPS = [*CORE_APPS, *feature_plugin_apps(PATRON_PLUGINS, _installed_plugin_names())]

LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/accounts/login/"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# The name authenticator apps show beside a user's two-step sign-in codes.
OTP_TOTP_ISSUER = "Patron"

# Invitation emails go through Django's email backend. Development prints them to the console.
EMAIL_BACKEND = os.environ.get(
    "PATRON_EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"
)
EMAIL_HOST = os.environ.get("PATRON_EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("PATRON_EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("PATRON_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("PATRON_EMAIL_PASSWORD", "")
EMAIL_USE_TLS = environment_flag(os.environ, "PATRON_EMAIL_USE_TLS")
DEFAULT_FROM_EMAIL = os.environ.get("PATRON_EMAIL_FROM", "patron@localhost")

# OIDC sign-in, or None when PATRON_OIDC_PROVIDER is not set. A broken setting stops startup.
OIDC = provider_settings(os.environ)

# LDAP sign-in, or None when PATRON_LDAP_URL is not set. A broken setting stops startup.
LDAP = ldap_settings(os.environ)

# WhiteNoise serves the static files straight from the core and from each app in INSTALLED_APPS,
# so an installed plugin's files are served too, with no collectstatic step. It lists them once,
# at startup, because the installed plugins are only known then.
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "patron" / "static"]
WHITENOISE_USE_FINDERS = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TIME_ZONE = "UTC"
