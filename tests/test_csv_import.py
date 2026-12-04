"""CSV import of Contacts: the dry run, the confirmed import, and the rows that fail.

Each test checks results through `Crm` calls only, as the spec's first test seam requires.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core.crm import Crm
from patron.core.permissions import PermissionDeniedError
from patron.core.record_lookup import NotFoundError

TWO_PEOPLE = "Name,Email\nMaria Ortega,maria@example.org\nJames Lee,james@example.org\n"


@pytest.fixture
def importer_crm(admin_crm: Crm) -> Crm:
    """A user who may import and write Contacts, but not Sensitive fields."""
    importer = User.objects.create_user(username="importer")
    permissions = ["core:contact.read", "core:contact.write", "core:contact.import"]
    role = admin_crm.create_role("Importer", permissions)
    admin_crm.create_group("Importers", role_ids=[role.id], member_ids=[importer.id])
    return Crm(importer)


def test_a_dry_run_lists_the_new_contacts_and_writes_nothing(admin_crm: Crm) -> None:
    report = admin_crm.dry_run_import("contacts", TWO_PEOPLE, ["name", "email"])

    assert [row.contact.heading for row in report.new_contacts] == ["Maria Ortega", "James Lee"]
    assert [row.line for row in report.new_contacts] == [2, 3]
    assert report.failed_rows == []
    assert admin_crm.search_contacts("Maria") == []
    assert admin_crm.search_contacts("James") == []


def test_importing_needs_the_import_permission_which_staff_lack(crm: Crm) -> None:
    with pytest.raises(PermissionDeniedError, match="core:contact.import"):
        crm.dry_run_import("contacts", TWO_PEOPLE, ["name", "email"])


def test_a_dry_run_shows_the_suggested_matches_and_the_matched_contacts(admin_crm: Crm) -> None:
    maria = admin_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "email": "maria@example.org"}
    )
    james = admin_crm.create_contact({"kind": "person", "name": "James Lee", "phone": "8175550100"})
    sheet = "Name,Email,Phone\nM. Ortega,MARIA@example.org,\nJim Lee,,(817) 555-0100\n"

    report = admin_crm.dry_run_import("contacts", sheet, ["name", "email", "phone"])

    assert [(row.line, row.contact.id) for row in report.matched_contacts] == [(2, maria.id)]
    assert [row.contact.heading for row in report.new_contacts] == ["Jim Lee"]
    [match] = report.suggested_matches
    assert [contact.heading for contact in match.pair] == ["Jim Lee", "James Lee"]
    assert match.matched_contact.id == james.id
    assert match.reason == "Same phone"
    assert admin_crm.suggested_matches() == []


def test_partial_and_corrupt_rows_fail_with_a_reason_and_the_others_still_import(
    admin_crm: Crm,
) -> None:
    sheet = (
        "Name,Email\n"
        "Maria Ortega,maria@example.org\n"
        "Bad Email,not-an-email\n"
        "Short row\n"
        "Long,row@example.org,extra\n"
        ",nobody@example.org\n"
        "Nul\x00Name,nul@example.org\n"
        "James Lee,james@example.org\n"
    )

    report = admin_crm.dry_run_import("contacts", sheet, ["name", "email"])

    assert [row.contact.heading for row in report.new_contacts] == ["Maria Ortega", "James Lee"]
    assert [(row.line, row.reason) for row in report.failed_rows] == [
        (3, "email: Enter a valid email address."),
        (4, "The row has 1 cell, but the header has 2."),
        (5, "The row has 3 cells, but the header has 2."),
        (6, "name: This field cannot be blank."),
        (7, "The row holds a NUL character, which a CSV file must not contain."),
    ]


def test_a_blank_row_is_skipped_and_not_reported(admin_crm: Crm) -> None:
    sheet = "Name,Email\n\nMaria Ortega,maria@example.org\n,\n"

    report = admin_crm.dry_run_import("contacts", sheet, ["name", "email"])

    assert [row.line for row in report.new_contacts] == [3]
    assert report.failed_rows == []


def test_a_row_that_spans_lines_reports_the_line_it_starts_on(admin_crm: Crm) -> None:
    sheet = 'Name,Street\n"Maria Ortega","12 Elm St\nApt 4"\nJames Lee,1 Oak St\n'

    report = admin_crm.dry_run_import("contacts", sheet, ["name", "street_address"])

    assert [row.line for row in report.new_contacts] == [2, 4]


def test_confirming_writes_each_row_as_the_admin_and_matches_the_dry_run(
    admin_crm: Crm, admin_user: User
) -> None:
    admin_crm.create_contact({"kind": "person", "name": "James Lee", "phone": "8175550100"})
    sheet = (
        "Name,Email,Phone\n"
        "Maria Ortega,maria@example.org,\n"
        "James Lee,james@example.org,817-555-0100\n"
    )
    mapping = ["name", "email", "phone"]
    dry_run = admin_crm.dry_run_import("contacts", sheet, mapping)

    report = admin_crm.confirm_import("contacts", sheet, mapping, dry_run_token="first")

    headings = [row.contact.heading for row in report.new_contacts]
    assert headings == [row.contact.heading for row in dry_run.new_contacts]
    assert headings == ["Maria Ortega", "James Lee"]
    assert [match.reason for match in report.suggested_matches] == ["Same phone"]
    assert admin_crm.suggested_matches() == report.suggested_matches
    for row in report.new_contacts:
        history = admin_crm.contact_history(row.contact.id)
        assert history[0].event_type == "contact.created"
        assert {entry.actor for entry in history} == {f"user:{admin_user.pk}"}


def test_columns_map_to_core_and_custom_fields_and_a_contact_is_a_person_by_default(
    admin_crm: Crm,
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    sheet = "Kind,Name,Pct,Notes\norganization,Ortega Law,1043,skip me\n,James Lee,2201,\n"

    report = admin_crm.confirm_import(
        "contacts", sheet, ["kind", "name", "precinct", ""], dry_run_token="first"
    )

    [firm, james] = [admin_crm.get_contact(row.contact.id) for row in report.new_contacts]
    assert (firm.fields["kind"], firm.fields["precinct"]) == ("organization", "1043")
    assert (james.fields["kind"], james.fields["precinct"]) == ("person", "2201")


def test_the_import_offers_every_field_the_actor_may_write_with_its_label(
    admin_crm: Crm, importer_crm: Crm
) -> None:
    admin_crm.add_custom_field("precinct", "Precinct")
    admin_crm.set_field_sensitive("phone", sensitive=True)

    admin_fields = admin_crm.import_fields("contacts")
    importer_fields = importer_crm.import_fields("contacts")

    assert (admin_fields["name"], admin_fields["precinct"]) == ("Name", "Precinct")
    assert admin_fields["phone"] == "Phone"
    assert "phone" not in importer_fields


def test_a_mapping_to_a_field_the_actor_may_not_write_is_refused(
    admin_crm: Crm, importer_crm: Crm
) -> None:
    admin_crm.set_field_sensitive("phone", sensitive=True)

    with pytest.raises(ValidationError, match="phone"):
        importer_crm.dry_run_import("contacts", "Name,Phone\nMaria,555\n", ["name", "phone"])


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        (["name", "name"], "Map each field to one column at most: Name."),
        (["name"], "Choose a field, or skip, for each of the 2 columns."),
        (["", "email"], "Map a column to Name."),
        (["name", "id"], "These are not fields you can import: id."),
    ],
)
def test_a_mapping_that_cannot_work_is_refused_before_any_row(
    admin_crm: Crm, mapping: list[str], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        admin_crm.dry_run_import("contacts", TWO_PEOPLE, mapping)


@pytest.mark.parametrize(
    ("text", "message"),
    [("", "The file is empty."), ("\ufeff\n\n", "The file is empty.")],
)
def test_an_empty_file_is_refused(admin_crm: Crm, text: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        admin_crm.dry_run_import("contacts", text, [])


def test_an_unknown_import_target_is_not_found(admin_crm: Crm) -> None:
    with pytest.raises(NotFoundError):
        admin_crm.dry_run_import("donations", TWO_PEOPLE, ["name", "email"])


def test_a_quote_never_closed_fails_its_row_instead_of_swallowing_the_rest(
    admin_crm: Crm,
) -> None:
    sheet = 'Name\nMaria Ortega\n"Alice\nBob\n'

    report = admin_crm.dry_run_import("contacts", sheet, ["name"])

    assert [row.contact.heading for row in report.new_contacts] == ["Maria Ortega"]
    assert [(row.line, row.reason) for row in report.failed_rows] == [
        (3, "A quote on this line is never closed, so the rest of the file could not be read.")
    ]


def test_a_stray_quote_fails_its_row_and_the_next_rows_still_import(admin_crm: Crm) -> None:
    sheet = 'Name,Email\n"Al"ice,alice@example.org\nJames Lee,james@example.org\n'

    report = admin_crm.dry_run_import("contacts", sheet, ["name", "email"])

    assert [row.contact.heading for row in report.new_contacts] == ["James Lee"]
    assert [(row.line, row.reason) for row in report.failed_rows] == [
        (2, "The row's quotes do not pair up, so its cells could not be read.")
    ]


def test_a_cell_longer_than_the_csv_modules_default_limit_still_reads(admin_crm: Crm) -> None:
    sheet = "Name,Notes\nAlice Ng," + "x" * 200_000 + "\nBob Ray,ok\n"

    report = admin_crm.dry_run_import("contacts", sheet, ["name", ""])

    assert [row.contact.heading for row in report.new_contacts] == ["Alice Ng", "Bob Ray"]


def test_a_file_over_the_size_limit_is_refused(admin_crm: Crm) -> None:
    sheet = "Name\n" + "Maria Ortega\n" * 500_000

    with pytest.raises(ValidationError, match="Split the file: an import takes at most 5 MB."):
        admin_crm.dry_run_import("contacts", sheet, ["name"])


def test_an_import_whose_required_field_the_actor_may_not_write_is_refused(
    admin_crm: Crm, importer_crm: Crm
) -> None:
    admin_crm.set_field_sensitive("name", sensitive=True)
    sheet = "Name,Email\nAlice Ng,alice@example.org\n"

    with pytest.raises(ValidationError, match="Every row needs name, which you may not write."):
        importer_crm.dry_run_import("contacts", sheet, ["", "email"])
