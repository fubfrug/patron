"""Shared fixtures: an Admin, a staff user, a volunteer, a `Crm` for some, and a staff client.

Users get Permissions only through Groups (ADR 0005), so each fixture user joins a Group.
The Admin joins the Admins Group the way an operator would, through `add_group_member`.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client

from patron.core import plugin_handlers
from patron.core.crm import Crm


@pytest.fixture
def admin_user(db: None) -> User:
    admin = User.objects.create_user(username="admin", password="correct horse battery")
    call_command("add_group_member", "Admins", "admin")
    return admin


@pytest.fixture
def admin_crm(admin_user: User) -> Crm:
    return Crm(admin_user)


@pytest.fixture
def staff_user(admin_crm: Crm) -> User:
    staff = User.objects.create_user(username="staff", password="correct horse battery")
    [staff_preset] = [role for role in admin_crm.list_roles() if role.name == "Staff"]
    admin_crm.create_group("Staff", role_ids=[staff_preset.id], member_ids=[staff.id])
    return staff


@pytest.fixture
def crm(staff_user: User) -> Crm:
    return Crm(staff_user)


@pytest.fixture
def volunteer_user(admin_crm: Crm) -> User:
    """A user who can read and write Contacts, but not Sensitive fields and notes."""
    volunteer = User.objects.create_user(username="volunteer")
    role = admin_crm.create_role("Volunteer", ["core:contact.read", "core:contact.write"])
    admin_crm.create_group("Volunteers", role_ids=[role.id], member_ids=[volunteer.id])
    return volunteer


@pytest.fixture
def admin_client(client: Client, admin_user: User) -> Client:
    client.force_login(admin_user)
    return client


@pytest.fixture
def staff_client(client: Client, staff_user: User) -> Client:
    client.force_login(staff_user)
    return client


@pytest.fixture
def no_plugin_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty the handler registry, so a handler a test registers stays in that test.

    Without it, the registry holds the widgets plugin's own handlers.
    """
    monkeypatch.setattr(plugin_handlers, "_merge_handlers", {})
    monkeypatch.setattr(plugin_handlers, "_erase_handlers", {})
    monkeypatch.setattr(plugin_handlers, "_erased_audit_columns", {})


@pytest.fixture
def widgets_installed(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)


@pytest.fixture
def eraser_user(admin_crm: Crm) -> User:
    """A user who may read, write, and erase Contacts, Sensitive data included."""
    eraser = User.objects.create_user(username="privacy-officer")
    role = admin_crm.create_role(
        "Privacy officer",
        [
            "core:contact.read",
            "core:contact.write",
            "core:contact.read_sensitive",
            "core:contact.erase",
        ],
    )
    admin_crm.create_group("Privacy", role_ids=[role.id], member_ids=[eraser.id])
    return eraser


@pytest.fixture
def eraser_crm(eraser_user: User) -> Crm:
    return Crm(eraser_user)
