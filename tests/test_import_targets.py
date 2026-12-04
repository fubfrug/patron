"""Import targets: a plugin registers its own, which the import offers while it is enabled."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from django.core.exceptions import ValidationError

from patron.core import import_targets
from patron.core.contact_matching import MatchResult
from patron.core.crm import Crm
from patron.core.import_targets import ImportTarget, register_import_target
from patron.core.record_lookup import NotFoundError


def import_widget_owner(crm: Crm, values: Mapping[str, str]) -> MatchResult:
    """A stand-in plugin target: each row names a widget's owner, found through matching."""
    if values.get("widget") == "broken":
        raise ValidationError({"widget": "This widget is broken."})
    return crm.find_or_suggest({"kind": "person", "name": values["owner"]})


WIDGETS = ImportTarget(
    name="widgets",
    label="Widgets",
    fields=lambda crm: {"owner": "Owner", "widget": "Widget"},
    required_fields=("owner",),
    import_row=import_widget_owner,
)


@pytest.fixture(autouse=True)
def widgets_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """Register the widgets target for one test only, beside the core's Contacts target."""
    monkeypatch.setattr(import_targets, "_import_targets", dict(import_targets._import_targets))
    register_import_target("widgets", WIDGETS)


def test_the_core_offers_contacts_and_a_plugin_target_waits_for_its_plugin(
    admin_crm: Crm,
) -> None:
    assert [target.name for target in admin_crm.import_targets()] == ["contacts"]
    with pytest.raises(NotFoundError):
        admin_crm.import_fields("widgets")

    admin_crm.install_plugin("widgets", accept_full_access=True)

    assert [target.name for target in admin_crm.import_targets()] == ["contacts", "widgets"]
    assert admin_crm.import_fields("widgets") == {"owner": "Owner", "widget": "Widget"}


def test_a_disabled_plugins_target_is_not_offered(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)
    admin_crm.disable_plugin("widgets")

    assert [target.name for target in admin_crm.import_targets()] == ["contacts"]


def test_rows_go_through_the_plugin_target_and_its_refusals_are_failed_rows(
    admin_crm: Crm,
) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)
    sheet = "Owner,Widget\nMaria Ortega,sprocket\nJames Lee,broken\n"

    report = admin_crm.dry_run_import("widgets", sheet, ["owner", "widget"])

    assert [row.contact.heading for row in report.new_contacts] == ["Maria Ortega"]
    assert [(row.line, row.reason) for row in report.failed_rows] == [
        (3, "widget: This widget is broken.")
    ]
