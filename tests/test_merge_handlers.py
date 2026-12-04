"""Seam 1: plugins' merge handlers run inside the merge, and a failing one undoes it all."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pytest_django.fixtures import Settings

from patron.core import contact_merge
from patron.core.contact_merge import MergeFailedError, register_merge_handler
from patron.core.crm import Crm
from patron.core.models import AuditEntry
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_manifest import parse_manifest


@pytest.fixture(autouse=True)
def no_registered_handlers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Empty the registry for each test, so a handler one test registers stays in that test.

    Without it, the registry holds the widgets plugin's own handler.
    """
    monkeypatch.setattr(contact_merge, "_merge_handlers", {})
    yield


@pytest.fixture
def widgets_installed(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)


def add_gizmos_requiring_widgets(settings: Settings, admin_crm: Crm) -> None:
    manifest = parse_manifest(
        'name = "gizmos"\nkind = "feature"\ncontract_versions = [1]\nrequires = ["widgets"]'
    )
    gizmos = DiscoveredPlugin("gizmos", "patron.gizmos", manifest, "")
    # Discovered first, so only the `requires` order can put widgets ahead of it.
    settings.PATRON_PLUGINS = (gizmos, *settings.PATRON_PLUGINS)
    admin_crm.install_plugin("gizmos")


def test_a_failing_merge_handler_changes_nothing(crm: Crm, widgets_installed: None) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    crm.add_note(absorbed.id, "Gave at the spring gala.")
    crm.add_tag(absorbed.id, "Donor")
    audit_rows_before = AuditEntry.objects.count()

    def refuse(kept_id: int, absorbed_id: int) -> None:
        raise RuntimeError("widgets could not move its records")

    register_merge_handler("widgets", refuse)

    with pytest.raises(MergeFailedError, match="Merge failed"):
        crm.merge_contacts(kept.id, absorbed.id)

    assert crm.get_contact(absorbed.id).id == absorbed.id
    assert [note.text for note in crm.get_contact(absorbed.id).notes] == [
        "Gave at the spring gala."
    ]
    assert crm.contact_tags(absorbed.id) == ["Donor"]
    assert crm.contact_tags(kept.id) == []
    assert AuditEntry.objects.count() == audit_rows_before


def test_merge_handlers_run_in_requires_order_with_both_ids(
    crm: Crm, admin_crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    add_gizmos_requiring_widgets(settings, admin_crm)
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    calls: list[tuple[str, int, int]] = []
    register_merge_handler(
        "gizmos", lambda kept_id, absorbed_id: calls.append(("gizmos", kept_id, absorbed_id))
    )
    register_merge_handler(
        "widgets", lambda kept_id, absorbed_id: calls.append(("widgets", kept_id, absorbed_id))
    )

    crm.merge_contacts(kept.id, absorbed.id)

    assert calls == [("widgets", kept.id, absorbed.id), ("gizmos", kept.id, absorbed.id)]


def test_the_handler_of_a_plugin_that_is_not_installed_does_not_run(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    calls: list[str] = []
    register_merge_handler("widgets", lambda kept_id, absorbed_id: calls.append("widgets"))

    crm.merge_contacts(kept.id, absorbed.id)

    assert calls == []


def test_a_disabled_plugins_handler_still_runs_so_its_records_follow_the_contact(
    crm: Crm, admin_crm: Crm, widgets_installed: None
) -> None:
    admin_crm.disable_plugin("widgets")
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    calls: list[str] = []
    register_merge_handler("widgets", lambda kept_id, absorbed_id: calls.append("widgets"))

    crm.merge_contacts(kept.id, absorbed.id)

    assert calls == ["widgets"]
