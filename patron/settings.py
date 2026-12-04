"""Django settings for Patron, read from environment variables.

`PATRON_SECRET_KEY` and `PATRON_DB_PASSWORD` have no default, so a deployment can't start with
a guessable value. Docker Compose supplies development values for both.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["PATRON_SECRET_KEY"]
DEBUG = os.environ.get("PATRON_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = os.environ.get("PATRON_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
]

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
        "NAME": os.environ.get("PATRON_DB_NAME", "patron"),
        "USER": os.environ.get("PATRON_DB_USER", "patron"),
        "PASSWORD": os.environ["PATRON_DB_PASSWORD"],
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
