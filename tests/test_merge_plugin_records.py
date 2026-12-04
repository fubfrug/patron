"""Seam 1: a merge moves a plugin's records through the plugin's own merge handler.

The widgets test plugin registers a real handler when Django loads it, the way a Feature
plugin does.
"""

from __future__ import annotations

import pytest

from patron.core import contact_merge
from patron.core.contact_merge import MergeFailedError
from patron.core.crm import Crm
from tests.widgets_plugin.models import Widget


@pytest.fixture(autouse=True)
def widgets_installed(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)


def widget_owners() -> dict[str, int | None]:
    return dict(Widget.objects.values_list("name", "contact_id"))


def test_the_kept_contact_gets_the_absorbed_contacts_plugin_records(crm: Crm) -> None:
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    Widget.objects.create(name="Sprocket", contact_id=kept.id)
    Widget.objects.create(name="Gear", contact_id=absorbed.id)

    crm.merge_contacts(kept.id, absorbed.id)

    assert widget_owners() == {"Sprocket": kept.id, "Gear": kept.id}


def test_a_plugin_record_no_handler_moves_makes_the_merge_fail(
    crm: Crm, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(contact_merge, "_merge_handlers", {})
    kept = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    absorbed = crm.create_contact({"kind": "person", "name": "María Ortega"})
    crm.add_tag(absorbed.id, "Donor")
    Widget.objects.create(name="Gear", contact_id=absorbed.id)

    with pytest.raises(MergeFailedError, match="Merge failed"):
        crm.merge_contacts(kept.id, absorbed.id)

    assert crm.get_contact(absorbed.id).id == absorbed.id
    assert crm.contact_tags(absorbed.id) == ["Donor"]
    assert widget_owners() == {"Gear": absorbed.id}
