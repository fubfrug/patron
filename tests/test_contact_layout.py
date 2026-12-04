"""Seam 1: an Admin arranges the Contact page through `Crm`, one layout per Contact kind."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.models import AuditEntry
from patron.core.permissions import PermissionDeniedError

REACH_HER = ("Reach her", ("phone", "email", "precinct"))
BEFORE_YOU_TALK = ("Before you talk", ("notes", "form_of_address"))


@pytest.fixture
def precinct(admin_crm: Crm) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")


@pytest.mark.usefixtures("precinct")
def test_an_admin_arranges_the_people_layout_in_named_sections(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.set_contact_layout("person", [BEFORE_YOU_TALK, REACH_HER])

    assert crm.contact_layout("person") == (BEFORE_YOU_TALK, REACH_HER)


@pytest.mark.usefixtures("precinct")
def test_people_and_organizations_have_separate_layouts(admin_crm: Crm, crm: Crm) -> None:
    organization_layout = crm.contact_layout("organization")

    admin_crm.set_contact_layout("person", [REACH_HER])

    assert crm.contact_layout("person") == (REACH_HER,)
    assert crm.contact_layout("organization") == organization_layout


def test_each_kind_starts_with_a_layout_that_shows_the_core_fields_and_panels(crm: Crm) -> None:
    for kind in ("person", "organization"):
        [(details_title, details), *panels] = crm.contact_layout(kind)
        assert (details_title, details[:2]) == ("Details", ("kind", "form_of_address"))
        assert "postal_code" in details
        assert panels == [
            ("Notes", ("notes",)),
            ("Tags", ("tags",)),
            ("Relationships", ("relationships",)),
        ]


def test_staff_cannot_change_a_layout(crm: Crm) -> None:
    with pytest.raises(PermissionDeniedError, match="core:access.manage"):
        crm.set_contact_layout("person", [("Reach her", ("phone",))])


@pytest.mark.parametrize(
    "sections",
    [
        [("Reach her", ("fax",))],
        [("Reach her", ("phone",)), ("Again", ("phone",))],
        [("", ("phone",))],
        [("x" * 101, ("phone",))],
    ],
    ids=["unknown item", "item placed twice", "blank title", "long title"],
)
def test_a_layout_with_a_mistake_is_refused_and_the_old_one_kept(
    admin_crm: Crm, sections: list[tuple[str, tuple[str, ...]]]
) -> None:
    before = admin_crm.contact_layout("person")

    with pytest.raises(ValidationError):
        admin_crm.set_contact_layout("person", sections)

    assert admin_crm.contact_layout("person") == before


def test_a_layout_for_an_unknown_kind_is_refused(admin_crm: Crm) -> None:
    with pytest.raises(ValidationError):
        admin_crm.set_contact_layout("robot", [("Reach her", ("phone",))])


def test_changing_a_layout_is_audited(admin_crm: Crm, admin_user: User) -> None:
    admin_crm.set_contact_layout("person", [("Reach her", ("phone",))])

    entries = AuditEntry.objects.filter(table_name="layout_sections", actor=f"user:{admin_user.pk}")
    assert {entry.event_type for entry in entries} == {
        "layout_section.created",
        "layout_section.deleted",
    }
