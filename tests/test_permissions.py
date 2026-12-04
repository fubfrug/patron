"""Seam 1: `Crm` grants a Permission only through a Group's Roles (ADR 0005)."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import ProgrammingError, connection

from patron.core.crm import Crm, PermissionDeniedError
from patron.core.models import Role

READ = "core:contact.read"
WRITE = "core:contact.write"
MANAGE = "core:access.manage"
READ_SENSITIVE = "core:contact.read_sensitive"
PLUGINS = "core:plugin.manage"
ERASE = "core:contact.erase"
IMPORT = "core:contact.import"


@pytest.fixture
def outsider(db: None) -> User:
    return User.objects.create_user(username="outsider")


@pytest.fixture
def member(db: None) -> User:
    return User.objects.create_user(username="member")


def test_a_user_with_no_group_cannot_read_or_change_any_contact(outsider: User) -> None:
    crm = Crm(outsider)

    assert crm.permissions() == frozenset()
    with pytest.raises(PermissionDeniedError, match=READ):
        crm.get_contact(1)
    with pytest.raises(PermissionDeniedError, match=READ):
        crm.contact_history(1)
    with pytest.raises(PermissionDeniedError, match=WRITE):
        crm.create_contact({"kind": "person", "name": "Bob Smith"})
    with pytest.raises(PermissionDeniedError, match=WRITE):
        crm.update_contact(1, {"name": "Bob Smith"})


def test_a_member_gets_the_permissions_of_their_groups_roles(
    admin_crm: Crm, crm: Crm, member: User
) -> None:
    contact = crm.create_contact({"kind": "person", "name": "Bob Smith"})
    reader = admin_crm.create_role("Reader", [READ])
    admin_crm.create_group("Readers", role_ids=[reader.id], member_ids=[member.id])

    member_crm = Crm(member)

    assert member_crm.permissions() == {READ}
    assert member_crm.get_contact(contact.id).fields["name"] == "Bob Smith"
    with pytest.raises(PermissionDeniedError, match=WRITE):
        member_crm.update_contact(contact.id, {"name": "Robert Smith"})


def test_permissions_from_several_groups_add_up(admin_crm: Crm, member: User) -> None:
    reader = admin_crm.create_role("Reader", [READ])
    writer = admin_crm.create_role("Writer", [WRITE])
    admin_crm.create_group("Readers", role_ids=[reader.id], member_ids=[member.id])
    admin_crm.create_group("Writers", role_ids=[writer.id], member_ids=[member.id])

    assert Crm(member).permissions() == {READ, WRITE}


def test_a_group_with_no_roles_grants_nothing(admin_crm: Crm, member: User) -> None:
    admin_crm.create_group("Volunteers", role_ids=[], member_ids=[member.id])

    assert Crm(member).permissions() == frozenset()


def test_a_role_held_by_a_group_the_user_is_not_in_grants_nothing(
    admin_crm: Crm, member: User, outsider: User
) -> None:
    reader = admin_crm.create_role("Reader", [READ])
    admin_crm.create_group("Readers", role_ids=[reader.id], member_ids=[member.id])

    assert Crm(outsider).permissions() == frozenset()


def test_leaving_a_group_takes_its_permissions_away(admin_crm: Crm, member: User) -> None:
    reader = admin_crm.create_role("Reader", [READ])
    group = admin_crm.create_group("Readers", role_ids=[reader.id], member_ids=[member.id])

    admin_crm.update_group(
        group.id, name="Readers", role_ids=[reader.id], member_ids=[], directory_groups=[]
    )

    assert Crm(member).permissions() == frozenset()


def test_removing_a_permission_from_a_role_takes_it_from_every_member(
    admin_crm: Crm, member: User
) -> None:
    editor = admin_crm.create_role("Editor", [READ, WRITE])
    admin_crm.create_group("Editors", role_ids=[editor.id], member_ids=[member.id])

    admin_crm.update_role(editor.id, name="Editor", permissions=[READ], requires_two_step=False)

    assert Crm(member).permissions() == {READ}


def test_the_core_ships_read_only_preset_roles(admin_crm: Crm) -> None:
    presets = {role.name: role for role in admin_crm.list_roles() if role.is_preset}

    assert set(presets) == {"Admin", "Staff"}
    assert set(presets["Admin"].permissions) == {
        READ,
        WRITE,
        READ_SENSITIVE,
        MANAGE,
        PLUGINS,
        ERASE,
        IMPORT,
    }
    assert set(presets["Staff"].permissions) == {READ, WRITE, READ_SENSITIVE}


def test_a_preset_role_cannot_be_edited(admin_crm: Crm) -> None:
    staff = _role_named(admin_crm, "Staff")

    with pytest.raises(ValidationError, match="Preset Roles are read-only"):
        admin_crm.update_role(staff.id, name="Staff", permissions=[READ], requires_two_step=False)

    assert set(_role_named(admin_crm, "Staff").permissions) == {READ, WRITE, READ_SENSITIVE}


def test_an_admin_clones_a_preset_and_edits_the_clone(admin_crm: Crm, member: User) -> None:
    staff = _role_named(admin_crm, "Staff")

    clone = admin_crm.clone_role(staff.id, name="Front desk")
    admin_crm.update_role(clone.id, name="Front desk", permissions=[READ], requires_two_step=False)
    admin_crm.create_group("Front desk", role_ids=[clone.id], member_ids=[member.id])

    assert clone.is_preset is False
    assert set(_role_named(admin_crm, "Front desk").permissions) == {READ}
    assert set(_role_named(admin_crm, "Staff").permissions) == {READ, WRITE, READ_SENSITIVE}
    assert Crm(member).permissions() == {READ}


def test_a_clone_starts_with_the_permissions_of_its_source(admin_crm: Crm) -> None:
    clone = admin_crm.clone_role(_role_named(admin_crm, "Admin").id, name="Deputy admin")

    assert set(clone.permissions) == {
        READ,
        WRITE,
        READ_SENSITIVE,
        MANAGE,
        PLUGINS,
        ERASE,
        IMPORT,
    }


def test_a_role_with_an_unknown_permission_is_refused(admin_crm: Crm) -> None:
    with pytest.raises(ValidationError, match="Unknown Permissions: core:everything.do"):
        admin_crm.create_role("Too much", [READ, "core:everything.do"])


def test_two_roles_cannot_share_a_name(admin_crm: Crm) -> None:
    with pytest.raises(ValidationError, match="name"):
        admin_crm.clone_role(_role_named(admin_crm, "Staff").id, name="Staff")


def test_a_group_with_a_missing_role_or_user_is_refused(admin_crm: Crm, member: User) -> None:
    with pytest.raises(ValidationError, match="role_ids"):
        admin_crm.create_group("Readers", role_ids=[999999], member_ids=[])
    with pytest.raises(ValidationError, match="member_ids"):
        admin_crm.create_group("Readers", role_ids=[], member_ids=[member.id, 999999])


def test_only_a_holder_of_access_manage_can_manage_access(crm: Crm, staff_user: User) -> None:
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.list_roles()
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.create_role("Everything", [READ, WRITE, MANAGE])
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.clone_role(1, name="Mine")
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.create_group("Mine", role_ids=[], member_ids=[staff_user.id])
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.list_groups()


def test_a_raw_insert_into_group_membership_with_no_actor_fails(member: User) -> None:
    with (
        pytest.raises(ProgrammingError, match="with no audit actor"),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO group_members (group_id, user_id)"
            " SELECT id, %s FROM groups WHERE name = 'Admins'",
            [member.id],
        )


def _role_named(crm: Crm, name: str) -> Role:
    return next(role for role in crm.list_roles() if role.name == name)


def test_add_group_member_refuses_an_unknown_group_or_user(member: User) -> None:
    with pytest.raises(CommandError, match="No Group"):
        call_command("add_group_member", "Nobody", "member")
    with pytest.raises(CommandError, match="No User"):
        call_command("add_group_member", "Admins", "nobody")


def test_without_access_manage_a_user_cannot_change_existing_roles_or_groups(
    admin_crm: Crm, crm: Crm, staff_user: User
) -> None:
    editable = admin_crm.create_role("Editable", [READ])
    admin = _role_named(admin_crm, "Admin")
    staff_group = next(group for group in admin_crm.list_groups() if group.name == "Staff")

    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.update_role(
            editable.id, name="Editable", permissions=[READ, MANAGE], requires_two_step=False
        )
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.update_group(
            staff_group.id,
            name="Staff",
            role_ids=[admin.id],
            member_ids=[staff_user.id],
            directory_groups=[],
        )
    for read_access in [crm.get_role, crm.get_group]:
        with pytest.raises(PermissionDeniedError, match=MANAGE):
            read_access(1)
    with pytest.raises(PermissionDeniedError, match=MANAGE):
        crm.list_users()

    assert _role_named(admin_crm, "Editable").permissions == [READ]
    assert [role.name for role in admin_crm.get_group(staff_group.id).roles.all()] == ["Staff"]
    assert crm.permissions() == {READ, WRITE, READ_SENSITIVE}
