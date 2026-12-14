"""Seam 1: a merge or an erasure refuses to run when some installed plugin can't take part.

Skipping such a plugin would leave its records behind: an erased person's details would stay
in it, or a merged duplicate's records would point at nothing.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from pytest_django.fixtures import Settings

from patron.core.contact_erasure import EraseFailedError
from patron.core.contact_merge import MergeFailedError
from patron.core.crm import Crm
from patron.core.models import AuditEntry
from patron.core.plugin_discovery import DiscoveredPlugin
from patron.core.plugin_handlers import register_erase_handler, register_merge_handler
from patron.core.plugin_manifest import parse_manifest
from patron.core.plugin_registry import find_plugin

pytestmark = pytest.mark.usefixtures("no_plugin_handlers")


def register_widgets_handlers() -> None:
    register_merge_handler("widgets", lambda kept_id, absorbed_id: None)
    register_erase_handler("widgets", lambda contact_id: None)


def add_gizmos_requiring_widgets(settings: Settings, admin_crm: Crm) -> None:
    manifest = parse_manifest(
        'name = "gizmos"\nkind = "feature"\ncontract_versions = [1]\nrequires = ["widgets"]'
    )
    gizmos = DiscoveredPlugin("gizmos", "patron.gizmos", manifest, "")
    settings.PATRON_PLUGINS = (*settings.PATRON_PLUGINS, gizmos)
    admin_crm.install_plugin("gizmos")
    register_merge_handler("gizmos", lambda kept_id, absorbed_id: None)
    register_erase_handler("gizmos", lambda contact_id: None)


def upgrade_widgets_to_require_gizmos(settings: Settings) -> None:
    """Make the installed widgets plugin's new release require gizmos, which requires it."""
    *shipped, widgets, gizmos = settings.PATRON_PLUGINS
    upgraded = replace(widgets, manifest=replace(widgets.manifest, requires=("gizmos",)))
    settings.PATRON_PLUGINS = (*shipped, upgraded, gizmos)


def test_an_erasure_refuses_when_an_installed_plugins_package_is_gone(
    admin_crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    register_widgets_handlers()
    contact = admin_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0101"}
    )
    settings.PATRON_PLUGINS = ()
    audit_rows_before = AuditEntry.objects.count()

    with pytest.raises(EraseFailedError, match="widgets"):
        admin_crm.erase_contact(contact.id)

    assert admin_crm.get_contact(contact.id).fields["phone"] == "817-555-0101"
    assert AuditEntry.objects.count() == audit_rows_before


def test_an_erasure_refuses_when_the_core_now_refuses_an_installed_plugin(
    admin_crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    register_widgets_handlers()
    contact = admin_crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    widgets = find_plugin("widgets")
    settings.PATRON_PLUGINS = (replace(widgets, refusal="It needs Plugin contract 2."),)

    with pytest.raises(EraseFailedError, match="widgets"):
        admin_crm.erase_contact(contact.id)


def test_an_erasure_refuses_when_an_installed_feature_plugin_has_no_erase_handler(
    admin_crm: Crm, widgets_installed: None
) -> None:
    register_merge_handler("widgets", lambda kept_id, absorbed_id: None)
    contact = admin_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0101"}
    )

    with pytest.raises(EraseFailedError, match="widgets"):
        admin_crm.erase_contact(contact.id)

    assert admin_crm.get_contact(contact.id).fields["phone"] == "817-555-0101"


def test_a_merge_refuses_when_an_installed_plugins_package_is_gone(
    crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    register_widgets_handlers()
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    settings.PATRON_PLUGINS = ()

    with pytest.raises(MergeFailedError, match="widgets"):
        crm.merge_contacts(kept.id, absorbed.id)

    assert crm.get_contact(absorbed.id).id == absorbed.id


def test_an_upgrade_that_makes_plugins_require_each_other_stops_an_erasure_cleanly(
    admin_crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    register_widgets_handlers()
    add_gizmos_requiring_widgets(settings, admin_crm)
    contact = admin_crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "phone": "817-555-0101"}
    )
    upgrade_widgets_to_require_gizmos(settings)

    with pytest.raises(EraseFailedError, match="Erase failed"):
        admin_crm.erase_contact(contact.id)

    assert admin_crm.get_contact(contact.id).fields["phone"] == "817-555-0101"


def test_an_upgrade_that_makes_plugins_require_each_other_stops_a_merge_cleanly(
    crm: Crm, admin_crm: Crm, widgets_installed: None, settings: Settings
) -> None:
    register_widgets_handlers()
    add_gizmos_requiring_widgets(settings, admin_crm)
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    upgrade_widgets_to_require_gizmos(settings)

    with pytest.raises(MergeFailedError, match="Merge failed"):
        crm.merge_contacts(kept.id, absorbed.id)

    assert crm.get_contact(absorbed.id).id == absorbed.id
