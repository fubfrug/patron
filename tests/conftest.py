"""Shared fixtures: an Admin, a staff user, a volunteer, a `Crm` for some, and a staff client.

Users get Permissions only through Groups (ADR 0005), so each fixture user joins a Group.
The Admin joins the Admins Group the way an operator would, through `add_group_member`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client

from patron.core import plugin_handlers
from patron.core.crm import Crm
from patron.donations.commands import RecordDonation
from patron.donations.deposit_batch_commands import CreateDepositBatch

# The Donations preset Roles the Admin joins in `page_records`, so every Donations page opens.
DONATIONS_PRESETS = {"Donations clerk", "Comptroller"}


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


@pytest.fixture
def donations_installed(admin_crm: Crm) -> None:
    admin_crm.install_plugin("donations")


@pytest.fixture
def page_records(admin_crm: Crm, admin_user: User, donations_installed: None) -> dict[str, int]:
    """Make a record of each kind a page path names, and let the Admin open the Donations pages.

    Return each record's ID by its placeholder in a page path, such as `{contact}`.
    """
    maria = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    presets = [role for role in admin_crm.list_roles() if role.name in DONATIONS_PRESETS]
    role_ids = [role.id for role in presets]
    admin_crm.create_group("Donations clerks", role_ids=role_ids, member_ids=[admin_user.id])
    donation = admin_crm.perform(RecordDonation(maria.id, date(2026, 3, 2), Decimal("20"), "cash"))
    batch = admin_crm.perform(CreateDepositBatch(date(2026, 3, 6)))
    [role] = admin_crm.list_roles()[:1]
    [group] = admin_crm.list_groups()[:1]
    return {
        "contact": maria.id,
        "role": role.id,
        "group": group.id,
        "donation": donation.id,
        "batch": batch.id,
    }


def _member_of_preset(admin_crm: Crm, username: str, preset_name: str) -> User:
    """Return a new user in a Group that holds one preset Role."""
    user = User.objects.create_user(username=username)
    [preset] = [role for role in admin_crm.list_roles() if role.name == preset_name]
    admin_crm.create_group(f"{preset_name} group", role_ids=[preset.id], member_ids=[user.id])
    return user


@pytest.fixture
def clerk_user(admin_crm: Crm, donations_installed: None) -> User:
    """A user with the Donations clerk preset Role, who records Donations."""
    return _member_of_preset(admin_crm, "clerk", "Donations clerk")


@pytest.fixture
def clerk_crm(clerk_user: User) -> Crm:
    return Crm(clerk_user)


@pytest.fixture
def comptroller_user(admin_crm: Crm, donations_installed: None) -> User:
    return _member_of_preset(admin_crm, "comptroller", "Comptroller")


@pytest.fixture
def comptroller_crm(comptroller_user: User) -> Crm:
    return Crm(comptroller_user)
