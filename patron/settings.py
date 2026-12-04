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
    "django_otp",
    "django_otp.plugins.otp_totp",
    "patron.core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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
EMAIL_USE_TLS = os.environ.get("PATRON_EMAIL_USE_TLS", "false").lower() == "true"
DEFAULT_FROM_EMAIL = os.environ.get("PATRON_EMAIL_FROM", "patron@localhost")

# OIDC sign-in. With PATRON_OIDC_REQUIRE_MFA set, a sign-in fails unless the provider reports
# multi-factor authentication.
OIDC_REQUIRE_MFA = os.environ.get("PATRON_OIDC_REQUIRE_MFA", "false").lower() == "true"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TIME_ZONE = "UTC"
