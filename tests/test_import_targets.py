"""Import targets: a plugin registers its own, which the import offers while it is enabled."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from patron.core import import_targets
from patron.core.crm import Crm
from patron.core.import_targets import ImportedRecord, ImportTarget, register_import_target
from patron.core.permissions import PermissionDeniedError
from patron.core.record_lookup import NotFoundError


def import_widget_owner(crm: Crm, values: Mapping[str, str]) -> ImportedRecord:
    """A stand-in plugin target: each row names a widget's owner, found through matching."""
    if values.get("widget") == "broken":
        raise ValidationError({"widget": "This widget is broken."})
    owner = crm.find_or_suggest({"kind": "person", "name": values["owner"]})
    return ImportedRecord(owner, f"the {values.get('widget', 'unnamed')} widget")


WIDGETS = ImportTarget(
    name="widgets",
    label="Widgets",
    permission="widgets:widget.write",
    fields=lambda crm: {"owner": "Owner", "widget": "Widget"},
    required_fields=("owner",),
    import_row=import_widget_owner,
)


@pytest.fixture(autouse=True)
def widgets_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """Register the widgets target for one test only, beside the core's Contacts target."""
    monkeypatch.setattr(import_targets, "_import_targets", dict(import_targets._import_targets))
    register_import_target("widgets", WIDGETS)


@pytest.fixture
def widget_editor(admin_crm: Crm, admin_user: User) -> Crm:
    """The Admin, with the widgets plugin installed and the Widget editor preset Role."""
    admin_crm.install_plugin("widgets", accept_full_access=True)
    [editor] = [role for role in admin_crm.list_roles() if role.name == "Widget editor"]
    admin_crm.create_group("Widget editors", role_ids=[editor.id], member_ids=[admin_user.id])
    return admin_crm


def test_a_plugin_target_waits_for_its_plugin(admin_crm: Crm) -> None:
    assert [target.name for target in admin_crm.import_targets()] == ["contacts"]
    with pytest.raises(NotFoundError):
        admin_crm.import_fields("widgets")


def test_an_enabled_plugins_target_is_offered_to_holders_of_its_permission(
    widget_editor: Crm,
) -> None:
    assert [target.name for target in widget_editor.import_targets()] == ["contacts", "widgets"]
    assert widget_editor.import_fields("widgets") == {"owner": "Owner", "widget": "Widget"}


def test_a_plugin_target_needs_its_own_permission_not_contact_import(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    assert [target.name for target in admin_crm.import_targets()] == ["contacts"]
    with pytest.raises(PermissionDeniedError, match="widgets:widget.write"):
        admin_crm.dry_run_import("widgets", "Owner\nMaria Ortega\n", ["owner"])


def test_a_disabled_plugins_target_is_not_offered(widget_editor: Crm) -> None:
    widget_editor.disable_plugin("widgets")

    assert [target.name for target in widget_editor.import_targets()] == ["contacts"]


def test_rows_go_through_the_plugin_target_and_its_refusals_are_failed_rows(
    widget_editor: Crm,
) -> None:
    sheet = "Owner,Widget\nMaria Ortega,sprocket\nJames Lee,broken\n"

    report = widget_editor.dry_run_import("widgets", sheet, ["owner", "widget"])

    assert [row.contact.heading for row in report.new_contacts] == ["Maria Ortega"]
    assert report.records_label == "Widgets"
    assert [row.summary for row in report.new_records] == ["the sprocket widget"]
    assert [(row.line, row.reason) for row in report.failed_rows] == [
        (3, "widget: This widget is broken.")
    ]


def test_a_contacts_import_lists_no_other_records(admin_crm: Crm) -> None:
    report = admin_crm.dry_run_import("contacts", "Name\nMaria Ortega\n", ["name"])

    assert report.records_label == ""
    assert report.new_records == []


def test_a_plugin_target_also_needs_contact_import(admin_crm: Crm, admin_user: User) -> None:
    """Every row can create a Contact, so the widget Permission alone does not allow it."""
    admin_crm.install_plugin("widgets", accept_full_access=True)
    editor = User.objects.create_user(username="editor")
    [preset] = [role for role in admin_crm.list_roles() if role.name == "Widget editor"]
    admin_crm.create_group("Widget editors", role_ids=[preset.id], member_ids=[editor.id])
    editor_crm = Crm(editor)

    assert editor_crm.import_targets() == []
    with pytest.raises(PermissionDeniedError, match="core:contact.import"):
        editor_crm.dry_run_import("widgets", "Owner\nMaria Ortega\n", ["owner"])
