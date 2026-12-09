"""Smoke tests: an Admin adds custom fields, marks fields Sensitive, and arranges layouts."""

from __future__ import annotations

import re

import pytest
from django.contrib.auth.models import User
from django.test import Client

from patron.core.crm import Crm


def test_an_admin_adds_a_custom_field(admin_client: Client, crm: Crm) -> None:
    added = admin_client.post("/setup/fields/", {"name": "precinct", "label": "Precinct"})
    fields_page = admin_client.get("/setup/fields/").text

    assert added.status_code == 302
    assert "precinct" in crm.writable_contact_fields()
    assert "Precinct" in fields_page


def test_a_custom_field_with_a_taken_name_shows_the_error(admin_client: Client) -> None:
    response = admin_client.post("/setup/fields/", {"name": "phone", "label": "Phone again"})

    assert response.status_code == 200
    assert "Another field or panel is already named phone." in response.text


def test_an_admin_marks_core_and_custom_fields_sensitive_then_one_standard_again(
    admin_client: Client, admin_crm: Crm, crm: Crm, volunteer_user: User
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    volunteer_crm = Crm(volunteer_user)

    admin_client.post("/setup/fields/sensitive/", {"sensitive": ["precinct", "phone"]})
    both_hidden = volunteer_crm.writable_contact_fields()
    admin_client.post("/setup/fields/sensitive/", {"sensitive": ["precinct"]})
    fields_page = admin_client.get("/setup/fields/").text

    assert "precinct" not in both_hidden
    assert "phone" not in both_hidden
    assert "phone" in volunteer_crm.writable_contact_fields()
    assert "precinct" not in volunteer_crm.writable_contact_fields()
    assert re.search(r'value="precinct"[^>]*checked', fields_page)
    assert not re.search(r'value="phone"[^>]*checked', fields_page)


def test_an_admin_arranges_the_people_layout(admin_client: Client, crm: Crm) -> None:
    layout = "# Reach her\nphone\nemail\n\n# Before you talk\nnotes\n"

    saved = admin_client.post("/setup/layout/person/", {"layout": layout})
    layout_page = admin_client.get("/setup/layout/person/").text

    assert saved.status_code == 302
    assert crm.contact_layout("person") == (
        ("Reach her", ("phone", "email")),
        ("Before you talk", ("notes",)),
    )
    assert "# Reach her\nphone\nemail\n\n# Before you talk\nnotes" in layout_page
    assert crm.contact_layout("organization")[0][0] == "Details"


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ("# Reach her\nfax\n", "Nothing offers these items: fax."),
        ("phone\n# Reach her\n", "Start the layout with a section title"),
    ],
)
def test_a_layout_with_a_mistake_shows_the_error(
    admin_client: Client, layout: str, message: str
) -> None:
    response = admin_client.post("/setup/layout/person/", {"layout": layout})

    assert response.status_code == 200
    assert message in response.text


def test_the_layout_page_lists_the_items_an_admin_may_place(
    admin_client: Client, admin_crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")

    page = admin_client.get("/setup/layout/organization/").text

    assert "precinct" in page
    assert "notes" in page


def test_an_unknown_kind_has_no_layout_page(admin_client: Client) -> None:
    assert admin_client.get("/setup/layout/robot/").status_code == 404


@pytest.mark.parametrize("path", ["/setup/fields/", "/setup/layout/person/"])
def test_staff_cannot_open_the_setup_pages(client: Client, staff_user: User, path: str) -> None:
    client.force_login(staff_user)

    assert client.get(path).status_code == 403
    assert client.post(path, {}).status_code == 403


@pytest.mark.parametrize(
    "path", ["/setup/fields/", "/setup/fields/sensitive/", "/setup/layout/person/"]
)
def test_the_setup_pages_require_sign_in(client: Client, db: None, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


def test_clearing_every_sensitive_field_and_emptying_a_layout_both_save(
    admin_client: Client, admin_crm: Crm
) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)

    cleared = admin_client.post("/setup/fields/sensitive/", {})
    emptied = admin_client.post("/setup/layout/person/", {"layout": ""})

    assert cleared.status_code == 302
    assert emptied.status_code == 302
    assert all(not field.is_sensitive for field in admin_crm.field_settings())
    assert admin_crm.contact_layout("person") == ()


def test_an_admin_places_key_figures_on_the_layout_page(admin_client: Client, crm: Crm) -> None:
    saved = admin_client.post(
        "/setup/layout/person/",
        {
            "layout": "# Reach her\nphone\n",
            "key_figures": "core:last_note\nphone\ncore:contact_since\n",
        },
    )
    layout_page = admin_client.get("/setup/layout/person/").text

    assert saved.status_code == 302
    assert crm.contact_key_figures("person") == ("core:last_note", "phone", "core:contact_since")
    assert "core:last_note\nphone\ncore:contact_since" in layout_page


def test_a_sixth_key_figure_shows_the_error_and_saves_nothing(
    admin_client: Client, crm: Crm
) -> None:
    six = "core:contact_since\ncore:last_note\nphone\nemail\ncity\nstate\n"

    response = admin_client.post(
        "/setup/layout/person/", {"layout": "# Reach her\nphone\n", "key_figures": six}
    )

    assert response.status_code == 200
    assert "Place at most 5 Key figures. You placed 6." in response.text
    assert crm.contact_layout("person")[0][0] == "Details"
    assert crm.contact_key_figures("person") == ()


def test_the_layout_page_lists_the_key_figures_an_admin_may_place(admin_client: Client) -> None:
    page = admin_client.get("/setup/layout/person/").text

    assert "<code>core:contact_since</code></dt><dd>Contact since (Key figure)" in page
    assert "<code>core:last_note</code></dt><dd>Last note (Key figure)" in page
