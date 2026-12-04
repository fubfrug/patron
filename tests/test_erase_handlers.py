"""Seam 1: plugins' erase handlers run inside the erasure, and a failing one undoes it all."""

from __future__ import annotations

import json

import pytest
from django.db import connection
from pytest_django.fixtures import Settings

from patron.core.audit_actor import audited_transaction
from patron.core.contact_erasure import EraseFailedError
from patron.core.crm import Crm
from patron.core.models import AuditEntry
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_handlers import register_erase_handler
from patron.core.plugin_manifest import parse_manifest
from tests.widgets_plugin.models import Widget

pytestmark = pytest.mark.usefixtures("no_plugin_handlers")


def add_gizmos_requiring_widgets(settings: Settings, admin_crm: Crm) -> None:
    manifest = parse_manifest(
        'name = "gizmos"\nkind = "feature"\ncontract_versions = [1]\nrequires = ["widgets"]'
    )
    gizmos = DiscoveredPlugin("gizmos", "patron.gizmos", manifest, "")
    # Discovered first, so only the `requires` order can put widgets ahead of it.
    settings.PATRON_PLUGINS = (gizmos, *settings.PATRON_PLUGINS)
    admin_crm.install_plugin("gizmos")


def erasures(crm: Crm, contact_id: int) -> list[AuditEntry]:
    history = crm.contact_history(contact_id)
    return [entry for entry in history if entry.event_type == "contact_erasure.created"]


def test_a_failing_erase_handler_changes_nothing(admin_crm: Crm, widgets_installed: None) -> None:
    contact = admin_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0101"}
    )
    admin_crm.update_contact(contact.id, {"phone": "817-555-0199"})
    admin_crm.add_note(contact.id, "Gave at the spring gala.")
    admin_crm.add_tag(contact.id, "Donor")
    history_before = [entry.changes for entry in admin_crm.contact_history(contact.id)]
    audit_rows_before = AuditEntry.objects.count()

    def refuse(contact_id: int) -> None:
        raise RuntimeError("widgets could not erase its records")

    register_erase_handler("widgets", refuse)

    with pytest.raises(EraseFailedError, match="Erase failed: widgets"):
        admin_crm.erase_contact(contact.id)

    after = admin_crm.get_contact(contact.id)
    assert after.fields["phone"] == "817-555-0199"
    assert after.fields["do_not_contact"] is False
    assert [note.text for note in after.notes] == ["Gave at the spring gala."]
    assert admin_crm.contact_tags(contact.id) == ["Donor"]
    assert [entry.changes for entry in admin_crm.contact_history(contact.id)] == history_before
    assert AuditEntry.objects.count() == audit_rows_before


def test_erase_handlers_run_in_requires_order_with_the_contact_id(
    admin_crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    add_gizmos_requiring_widgets(settings, admin_crm)
    contact = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    calls: list[tuple[str, int]] = []
    register_erase_handler("gizmos", lambda contact_id: calls.append(("gizmos", contact_id)))
    register_erase_handler("widgets", lambda contact_id: calls.append(("widgets", contact_id)))

    admin_crm.erase_contact(contact.id)

    assert calls == [("widgets", contact.id), ("gizmos", contact.id)]
    [entry] = erasures(admin_crm, contact.id)
    assert entry.changes["plugins"]["new"] == ["widgets", "gizmos"]


def test_the_erase_handler_of_a_plugin_that_is_not_installed_does_not_run(
    admin_crm: Crm,
) -> None:
    contact = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    calls: list[str] = []
    register_erase_handler("widgets", lambda contact_id: calls.append("widgets"))

    admin_crm.erase_contact(contact.id)

    assert calls == []
    [entry] = erasures(admin_crm, contact.id)
    assert entry.changes["plugins"]["new"] == []


def test_a_disabled_plugins_erase_handler_still_runs(
    admin_crm: Crm, widgets_installed: None
) -> None:
    admin_crm.disable_plugin("widgets")
    contact = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    calls: list[str] = []
    register_erase_handler("widgets", lambda contact_id: calls.append("widgets"))

    admin_crm.erase_contact(contact.id)

    assert calls == ["widgets"]


def test_an_erasure_blanks_the_audit_columns_a_plugin_declares_and_keeps_the_rest(
    admin_crm: Crm, widgets_installed: None
) -> None:
    contact = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    with connection.cursor() as cursor:
        # The widgets table is not audited outside this test; this makes it an audited model.
        cursor.execute(
            "CREATE TRIGGER widgets_audit AFTER INSERT OR UPDATE OR DELETE ON widgets"
            " FOR EACH ROW EXECUTE FUNCTION audit_row_change('widget', 'contact_id')"
        )
    with audited_transaction("system:test"):
        Widget.objects.create(name="Lucky gnome", contact_id=contact.id)

    def erase_widget_names(contact_id: int) -> None:
        Widget.objects.filter(contact_id=contact_id).update(name="")

    register_erase_handler("widgets", erase_widget_names, audit_columns={"widgets": ["name"]})

    admin_crm.erase_contact(contact.id)

    widget_rows = AuditEntry.objects.filter(table_name="widgets").order_by("sequence")
    assert "Lucky gnome" not in json.dumps([row.changes for row in widget_rows])
    assert [row.changes["contact_id"]["new"] for row in widget_rows[:1]] == [contact.id]
    [entry] = erasures(admin_crm, contact.id)
    assert entry.changes["audit_redactions"]["new"]["widgets"] == {"columns": ["name"]}
