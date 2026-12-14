"""The Key figures row on the Contact page shows what an Admin placed, as its reader may see it."""

from __future__ import annotations

import re

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from django.utils.formats import date_format

from patron.core import key_figures
from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm
from patron.core.key_figures import Figure, KeyFigure, register_key_figure

DETAILS = ("Details", ("name",))
ROW = re.compile(r'<section class="key-figures".*?</section>', re.DOTALL)


@pytest.fixture
def maria(crm: Crm) -> int:
    return crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0142"}
    ).id


@pytest.fixture
def volunteer_client(client: Client, volunteer_user: User) -> Client:
    client.force_login(volunteer_user)
    return client


def _row(client: Client, contact_id: int) -> str:
    """Return the Key figures row of the Contact page, or "" when the page has none."""
    page = client.get(f"/contacts/{contact_id}/").text
    found = ROW.search(page)
    return found.group(0) if found else ""


def _labels(row: str) -> list[str]:
    return re.findall(r"<dt>(.*?)</dt>", row)


def _today() -> str:
    return date_format(timezone.localdate(), "M j, Y")


def test_no_row_shows_until_an_admin_places_key_figures(staff_client: Client, maria: int) -> None:
    page = staff_client.get(f"/contacts/{maria}/").text

    assert "key-figures" not in page


def test_the_row_shows_the_key_figures_in_the_admins_order(
    admin_crm: Crm, staff_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout(
        "person", [DETAILS], key_figures=["phone", "core:contact_since", "core:last_note"]
    )
    admin_crm.add_note(maria, "Wants a yard sign")

    row = _row(staff_client, maria)

    assert _labels(row) == ["Phone", "Contact since", "Last note"]
    assert 'href="tel:817-555-0142"' in row


def test_contact_since_shows_the_day_the_contact_was_created(
    admin_crm: Crm, staff_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since"])

    assert _today() in _row(staff_client, maria)


def test_last_note_shows_the_date_and_author_of_the_newest_note(
    admin_crm: Crm, crm: Crm, staff_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:last_note"])
    admin_crm.add_note(maria, "Met at the fish fry")
    crm.add_note(maria, "Wants a yard sign")

    row = _row(staff_client, maria)

    assert _labels(row) == ["Last note"]
    assert _today() in row
    assert "By staff" in row


def test_last_note_skips_a_sensitive_note_the_reader_may_not_see(
    admin_crm: Crm, crm: Crm, volunteer_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:last_note"])
    admin_crm.add_note(maria, "Met at the fish fry")
    crm.add_note(maria, "Going through a divorce", sensitive=True)

    row = _row(volunteer_client, maria)

    assert "By admin" in row
    assert "By staff" not in row


def test_a_sensitive_field_is_hidden_and_the_row_closes_up(
    admin_crm: Crm, admin_user: User, volunteer_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since", "phone"])
    admin_crm.set_field_sensitive("phone", sensitive=True)
    admin_client = Client()
    admin_client.force_login(admin_user)

    assert _labels(_row(admin_client, maria)) == ["Contact since", "Phone"]
    volunteer_row = _row(volunteer_client, maria)
    assert _labels(volunteer_row) == ["Contact since"]
    assert "817-555-0142" not in volunteer_row


def test_the_row_does_not_show_when_the_reader_may_see_none_of_it(
    admin_crm: Crm, crm: Crm, volunteer_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["phone", "core:last_note"])
    admin_crm.set_field_sensitive("phone", sensitive=True)
    crm.add_note(maria, "Going through a divorce", sensitive=True)

    page = volunteer_client.get(f"/contacts/{maria}/").text

    assert "key-figures" not in page


def test_a_field_with_no_value_drops_out_of_the_row(
    admin_crm: Crm, staff_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["email", "core:contact_since"])

    assert _labels(_row(staff_client, maria)) == ["Contact since"]


def test_organizations_have_their_own_row(admin_crm: Crm, crm: Crm, staff_client: Client) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["core:contact_since"])
    acme = crm.create_contact({"kind": "organization", "name": "Acme"}).id

    assert _row(staff_client, acme) == ""


# A plugin's Key figure, registered for the widgets plugin as its AppConfig would.


def _widget_count(crm: Crm, record: ContactRecord) -> Figure:
    return Figure("3", note="Last one in March")


WIDGET_COUNT = KeyFigure("widgets:count", "Widgets", "widgets:widget.read", _widget_count)


@pytest.fixture
def widget_figure(monkeypatch: pytest.MonkeyPatch, widgets_installed: None) -> None:
    """Register the widgets plugin's Key figure for this test only."""
    registry = key_figures._key_figures
    monkeypatch.setattr(registry, "_items", dict(registry._items))
    register_key_figure("widgets", WIDGET_COUNT)


@pytest.fixture
def widget_reader_client(client: Client, admin_crm: Crm) -> Client:
    reader = User.objects.create_user(username="widget-reader")
    role = admin_crm.create_role("Widget staff", ["core:contact.read", "widgets:widget.read"])
    admin_crm.create_group("Widget staff", role_ids=[role.id], member_ids=[reader.id])
    client.force_login(reader)
    return client


@pytest.mark.usefixtures("widget_figure")
def test_a_plugin_offers_a_key_figure_through_the_catalog(
    admin_crm: Crm, widget_reader_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout(
        "person", [DETAILS], key_figures=["core:contact_since", "widgets:count", "phone"]
    )

    row = _row(widget_reader_client, maria)

    assert _labels(row) == ["Contact since", "Widgets", "Phone"]
    assert "Last one in March" in row


@pytest.mark.usefixtures("widget_figure")
def test_a_reader_without_the_plugins_permission_does_not_see_its_key_figure(
    admin_crm: Crm, volunteer_client: Client, maria: int
) -> None:
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=["widgets:count", "phone"])

    assert _labels(_row(volunteer_client, maria)) == ["Phone"]


@pytest.mark.usefixtures("widget_figure")
def test_a_disabled_plugins_key_figure_drops_out_and_comes_back_in_place(
    admin_crm: Crm, widget_reader_client: Client, maria: int
) -> None:
    placed = ["core:contact_since", "widgets:count", "phone"]
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=placed)

    admin_crm.disable_plugin("widgets")
    assert _labels(_row(widget_reader_client, maria)) == ["Contact since", "Phone"]
    # Saving the layout while the plugin is off keeps its Key figure in place.
    admin_crm.set_contact_layout("person", [DETAILS], key_figures=placed)

    admin_crm.enable_plugin("widgets")
    assert _labels(_row(widget_reader_client, maria)) == ["Contact since", "Widgets", "Phone"]
