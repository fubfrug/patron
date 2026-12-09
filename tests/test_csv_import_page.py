"""Smoke tests: an Admin uploads a CSV file, maps its columns, reads the dry run, and confirms."""

from __future__ import annotations

import re

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import Client

from patron.core.crm import Crm

SHEET = (
    "﻿Full name,E-mail,Precinct,Notes\n"
    "Maria Ortega,maria@example.org,1043,met at gala\n"
    "Jim Lee,,2201,\n"
    "Bad Email,not-an-email,,\n"
)


@pytest.fixture
def admin_client(client: Client, admin_user: User) -> Client:
    client.force_login(admin_user)
    return client


def upload(client: Client, text: str = SHEET, encoding: str = "utf-8") -> str:
    sheet = SimpleUploadedFile("donors.csv", text.encode(encoding), content_type="text/csv")
    return client.post("/contacts/import/", {"target": "contacts", "file": sheet}).text


def dry_run(client: Client, mapping: list[str]) -> str:
    columns = {f"column_{index}": name for index, name in enumerate(mapping)}
    return client.post("/contacts/import/dry-run/", columns).text


def confirm(client: Client, dry_run_page: str) -> HttpResponse:
    """Press the dry run page's Confirm button, sending the token the page holds."""
    [token] = re.findall(r'name="dry_run" value="([^"]+)"', dry_run_page)
    return client.post("/contacts/import/confirm/", {"dry_run": token})


def test_the_mapping_page_lists_each_column_with_a_guessed_field(
    admin_client: Client, admin_crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    home = admin_client.get("/").text

    page = upload(admin_client)

    assert 'href="/contacts/import/"' in home
    assert "Full name" in page
    assert '<option value="precinct" selected>Precinct</option>' in page
    assert '<option value="" selected>Skip this column</option>' in page


def test_the_dry_run_page_lists_new_contacts_suggested_matches_and_failed_rows(
    admin_client: Client, admin_crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    admin_crm.create_contact({"kind": "person", "name": "Jim Lee", "postal_code": "76104"})
    sheet = (
        "Full name,E-mail,Precinct,ZIP\n"
        "Maria Ortega,maria@example.org,1043,\n"
        "Jim Lee,,2201,76104\n"
        "Bad Email,not-an-email,,\n"
    )
    upload(admin_client, sheet)

    page = dry_run(admin_client, ["name", "email", "precinct", "postal_code"])

    assert "Nothing has been imported yet" in page
    assert "Maria Ortega" in page
    assert "Same name and ZIP" in page
    assert "Line 4" in page
    assert "email: Enter a valid email address." in page
    assert '<button type="submit">Confirm the import</button>' in page
    assert admin_crm.search_contacts("Maria") == []


def test_confirming_imports_the_rows_the_dry_run_showed(
    admin_client: Client, admin_crm: Crm
) -> None:
    upload(admin_client)
    preview = dry_run(admin_client, ["name", "email", "", ""])

    page = confirm(admin_client, preview).text

    [maria] = admin_crm.search_contacts("Maria Ortega")
    assert "The import is done" in page
    assert f'href="/contacts/{maria.id}/"' in page
    assert len(admin_crm.search_contacts("Jim Lee")) == 1
    assert confirm(admin_client, preview).url == "/contacts/import/"


def test_a_confirm_whose_dry_run_another_request_already_imported_is_refused(
    admin_client: Client, admin_crm: Crm
) -> None:
    upload(admin_client, "Name\nJim Lee\n")
    preview = dry_run(admin_client, ["name"])
    [token] = re.findall(r'name="dry_run" value="([^"]+)"', preview)
    # A Confirm that ran at the same moment, whose session change this request didn't see.
    admin_crm.confirm_import("contacts", "Name\nJim Lee\n", ["name"], dry_run_token=token)

    page = confirm(admin_client, preview).text

    assert "already confirmed" in page
    assert len(admin_crm.search_contacts("Jim Lee")) == 1


def test_confirming_an_older_dry_run_from_another_tab_is_refused(
    admin_client: Client, admin_crm: Crm
) -> None:
    upload(admin_client, "Name\nAlice Ng\n")
    alice_preview = dry_run(admin_client, ["name"])
    upload(admin_client, "Name\nBob Ray\n")
    bob_preview = dry_run(admin_client, ["name"])

    stale = confirm(admin_client, alice_preview).text

    assert "That dry run is out of date" in stale
    assert admin_crm.search_contacts("Alice") == []
    assert admin_crm.search_contacts("Bob") == []
    confirm(admin_client, bob_preview)
    assert len(admin_crm.search_contacts("Bob Ray")) == 1


def test_a_mapping_that_cannot_work_is_shown_on_the_mapping_page(admin_client: Client) -> None:
    upload(admin_client)

    page = dry_run(admin_client, ["", "email", "", ""])

    assert "Map a column to Name." in page
    assert "Full name" in page


def test_a_file_that_is_not_utf8_is_refused(admin_client: Client) -> None:
    page = upload(admin_client, "Name\nJosé Núñez\n", encoding="utf-16")

    assert "Save the file as CSV in UTF-8" in page


def test_a_dry_run_with_no_uploaded_file_goes_back_to_the_upload(admin_client: Client) -> None:
    response = admin_client.post("/contacts/import/dry-run/", {"column_0": "name"})

    assert response.url == "/contacts/import/"


def test_staff_without_the_import_permission_are_refused(staff_client: Client) -> None:
    assert staff_client.get("/contacts/import/").status_code == 403


def test_a_mapping_refused_at_confirm_goes_back_to_the_mapping_page(
    client: Client, admin_crm: Crm
) -> None:
    importer = User.objects.create_user(username="importer")
    permissions = ["core:contact.read", "core:contact.write", "core:contact.import"]
    role = admin_crm.create_role("Importer", permissions)
    admin_crm.create_group("Importers", role_ids=[role.id], member_ids=[importer.id])
    client.force_login(importer)
    upload(client)
    preview = dry_run(client, ["name", "email", "", ""])
    admin_crm.set_field_sensitive("email", sensitive=True)

    page = confirm(client, preview).text

    assert "These are not fields you can import: email." in page
    assert admin_crm.search_contacts("Maria") == []
