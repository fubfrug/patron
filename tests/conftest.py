"""Shared fixtures: a staff user and a `Crm` obtained for that user."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User

from patron.core.crm import Crm


@pytest.fixture
def staff_user(db: None) -> User:
    return User.objects.create_user(username="staff", password="correct horse battery")


@pytest.fixture
def crm(staff_user: User) -> Crm:
    return Crm(staff_user)
