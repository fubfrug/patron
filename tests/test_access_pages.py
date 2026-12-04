"""Smoke tests: Admins manage Roles, Groups, and membership on pages; denial reads plainly."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm


@pytest.fixture
def admin_client(client: Client, admin_user: User) -> Client:
    client.force_login(admin_user)
    return client


def test_a_denied_page_says_which_permission_is_missing(client: Client, db: None) -> None:
    outsider = User.objects.create_user(username="outsider")
    client.force_login(outsider)

    response = client.get("/contacts/1/")

    assert response.status_code == 403
    assert "Permission denied" in response.text
    assert "core:contact.read" in response.text


def test_staff_without_access_manage_cannot_open_the_access_pages(
    client: Client, staff_user: User
) -> None:
    client.force_login(staff_user)

    for path in ["/access/roles/", "/access/roles/new/", "/access/groups/"]:
        response = client.get(path)
        assert response.status_code == 403
        assert "core:access.manage" in response.text


def test_the_roles_page_lists_the_presets(admin_client: Client) -> None:
    response = admin_client.get("/access/roles/")

    assert response.status_code == 200
    assert "Admin" in response.text
    assert "Staff" in response.text
    assert "Preset" in response.text


def test_an_admin_creates_a_role(admin_client: Client, admin_crm: Crm) -> None:
    form = {"name": "Reader", "permissions": ["core:contact.read"]}

    response = admin_client.post("/access/roles/new/", form, follow=True)

    assert response.status_code == 200
    reader = next(role for role in admin_crm.list_roles() if role.name == "Reader")
    assert reader.permissions == ["core:contact.read"]


def test_an_admin_clones_a_preset_and_edits_the_clone(admin_client: Client, admin_crm: Crm) -> None:
    staff = next(role for role in admin_crm.list_roles() if role.name == "Staff")

    preset_page = admin_client.get(f"/access/roles/{staff.id}/")
    cloned = admin_client.post(f"/access/roles/{staff.id}/clone/", {"name": "Front desk"})
    edited = admin_client.post(
        cloned.url, {"name": "Front desk", "permissions": ["core:contact.read"]}, follow=True
    )

    assert "read-only" in preset_page.text
    assert edited.status_code == 200
    clone = next(role for role in admin_crm.list_roles() if role.name == "Front desk")
    assert clone.permissions == ["core:contact.read"]


def test_editing_a_preset_shows_that_presets_are_read_only(
    admin_client: Client, admin_crm: Crm
) -> None:
    staff = next(role for role in admin_crm.list_roles() if role.name == "Staff")

    response = admin_client.post(
        f"/access/roles/{staff.id}/", {"name": "Staff", "permissions": ["core:contact.read"]}
    )

    assert response.status_code == 200
    assert "Preset Roles are read-only" in response.text


def test_an_admin_creates_a_group_and_changes_its_members(
    admin_client: Client, admin_crm: Crm
) -> None:
    member = User.objects.create_user(username="maria")
    staff = next(role for role in admin_crm.list_roles() if role.name == "Staff")

    created = admin_client.post(
        "/access/groups/new/",
        {"name": "Volunteers", "role_ids": [staff.id], "member_ids": [member.id]},
    )
    group_page = admin_client.get(created.url)
    admin_client.post(created.url, {"name": "Volunteers", "role_ids": [staff.id], "member_ids": []})

    assert "maria" in group_page.text
    assert "Staff" in group_page.text
    assert Crm(member).permissions() == frozenset()


def test_a_missing_role_or_group_is_a_404(admin_client: Client) -> None:
    assert admin_client.get("/access/roles/999999/").status_code == 404
    assert admin_client.get("/access/groups/999999/").status_code == 404


def test_an_admin_maps_directory_groups_to_a_group(admin_client: Client, admin_crm: Crm) -> None:
    created = admin_client.post(
        "/access/groups/new/",
        {"name": "Staff", "directory_groups": "staff@example.org\n\n  Office Staff  \n"},
    )
    group_page = admin_client.get(created.url)
    admin_client.post(created.url, {"name": "Staff", "directory_groups": ""})

    group = next(group for group in admin_crm.list_groups() if group.name == "Staff")
    assert "Office Staff\nstaff@example.org</textarea>" in group_page.text
    assert group.directory_groups == []
