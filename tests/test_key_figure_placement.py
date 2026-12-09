"""Seam 1: an Admin places Key figures in the Contact page layout through `Crm`."""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.key_figures import KeyFigure, register_key_figure
from patron.core.permissions import PermissionDeniedError

DETAILS = ("Details", ("phone",))


def test_no_key_figures_are_placed_until_an_admin_places_them(crm: Crm) -> None:
    assert crm.contact_key_figures("person") == ()
    assert crm.contact_key_figures("organization") == ()


def test_an_admin_places_key_figures_and_their_order_is_kept(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.set_contact_layout(
        "person", [DETAILS], key_figures=["core:last_note", "phone", "core:contact_since"]
    )

    assert crm.contact_key_figures("person") == ("core:last_note", "phone", "core:contact_since")


def test_people_and_organizations_have_separate_key_figures(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since"])
    admin_crm.set_contact_layout("organization", [DETAILS], key_figures=["core:last_note", "email"])

    assert crm.contact_key_figures("person") == ("core:contact_since",)
    assert crm.contact_key_figures("organization") == ("core:last_note", "email")


def test_an_admin_removes_key_figures(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since", "phone"])

    admin_crm.set_contact_layout("person", [DETAILS], key_figures=[])

    assert crm.contact_key_figures("person") == ()


def test_saving_only_the_sections_keeps_the_key_figures(admin_crm: Crm, crm: Crm) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since"])

    admin_crm.set_contact_layout("person", [("Reach her", ("email",))])

    assert crm.contact_key_figures("person") == ("core:contact_since",)


def test_an_admin_places_five_key_figures(admin_crm: Crm, crm: Crm) -> None:
    five = ["core:contact_since", "core:last_note", "phone", "email", "city"]

    admin_crm.set_contact_layout("person", [DETAILS], key_figures=five)

    assert crm.contact_key_figures("person") == tuple(five)


@pytest.mark.parametrize(
    "key_figures",
    [
        ["core:contact_since", "core:last_note", "phone", "email", "city", "state"],
        ["shoe_size"],
        ["notes"],
        ["phone", "phone"],
    ],
    ids=["a sixth key figure", "unknown item", "a panel", "placed twice"],
)
def test_a_row_with_a_mistake_is_refused_and_the_old_layout_kept(
    admin_crm: Crm, key_figures: list[str]
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since"])
    before = admin_crm.contact_layout("person")

    with pytest.raises(ValidationError):
        admin_crm.set_contact_layout("person", [("Changed", ("email",))], key_figures=key_figures)

    assert admin_crm.contact_layout("person") == before
    assert admin_crm.contact_key_figures("person") == ("core:contact_since",)


def test_a_key_figure_cannot_sit_in_a_section(admin_crm: Crm) -> None:
    with pytest.raises(ValidationError, match="core:last_note"):
        admin_crm.set_contact_layout("person", [("Details", ("phone", "core:last_note"))])


def test_staff_cannot_place_key_figures(crm: Crm) -> None:
    with pytest.raises(PermissionDeniedError, match="core:access.manage"):
        crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since"])


def test_a_custom_field_named_like_a_key_figure_stays_a_field(admin_crm: Crm, crm: Crm) -> None:
    """A custom field named before Key figures existed keeps its name, label, and place."""
    admin_crm.add_custom_field("last_note", "Legacy note")
    sections = [("Details", ("phone", "last_note"))]

    admin_crm.set_contact_layout("person", sections, key_figures=["core:last_note", "last_note"])

    assert crm.contact_layout("person") == tuple(sections)
    assert crm.contact_key_figures("person") == ("core:last_note", "last_note")
    fields = {field.name: field.label for field in admin_crm.field_settings()}
    assert fields["last_note"] == "Legacy note"


def test_a_key_figure_name_starts_with_its_plugins_name() -> None:
    figure = KeyFigure("count", "Widgets", "widgets:widget.read", lambda crm, record: None)

    with pytest.raises(ValueError, match="widgets:"):
        register_key_figure("widgets", figure)
