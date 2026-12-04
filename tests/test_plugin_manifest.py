"""The Plugin manifest: what a valid `plugin.toml` declares, and the clear refusal of a bad one."""

from __future__ import annotations

from pathlib import Path

import pytest

from patron.core.plugin_manifest import InvalidManifestError, load_manifest, parse_manifest

WIDGETS_MANIFEST = Path(__file__).parent / "widgets_plugin" / "plugin.toml"

MINIMAL = """
name = "widgets"
kind = "feature"
contract_versions = [1]
"""


def test_the_widgets_manifest_declares_everything_a_plugin_can_declare() -> None:
    manifest = load_manifest(WIDGETS_MANIFEST)

    assert manifest.name == "widgets"
    assert manifest.kind == "feature"
    assert manifest.contract_versions == (1,)
    assert manifest.requires == ()
    assert manifest.webhook_inbox is False
    assert manifest.retention_notice.startswith("Keep widget records")
    assert manifest.permissions == {
        "widgets:widget.read": "Read widgets",
        "widgets:widget.write": "Create and change widgets",
    }
    assert manifest.settings["greeting"].description.startswith("The text shown")
    assert manifest.settings["greeting"].secret is False
    assert manifest.preset_roles["Widget reader"] == ("widgets:widget.read",)
    assert manifest.requested_permissions == ("core:contact.read",)


def test_a_minimal_manifest_gets_empty_defaults() -> None:
    manifest = parse_manifest(MINIMAL)

    assert manifest.requires == ()
    assert manifest.permissions == {}
    assert manifest.settings == {}
    assert manifest.preset_roles == {}
    assert manifest.webhook_inbox is False
    assert manifest.retention_notice == ""
    assert manifest.requested_permissions == ()


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("name = ", "not valid TOML"),
        ('kind = "feature"\ncontract_versions = [1]', "name is required"),
        ('name = "Widgets!"\nkind = "feature"\ncontract_versions = [1]', "name must be"),
        ('name = "core"\nkind = "feature"\ncontract_versions = [1]', "name core is reserved"),
        ('name = "widgets"\nkind = "gadget"\ncontract_versions = [1]', "kind must be"),
        ('name = "widgets"\nkind = "feature"', "contract_versions is required"),
        ('name = "widgets"\nkind = "feature"\ncontract_versions = []', "contract_versions must"),
        ('name = "widgets"\nkind = "feature"\ncontract_versions = ["1"]', "contract_versions must"),
        (MINIMAL + 'requires = "donations"', "requires must be a list"),
        (MINIMAL + 'requires = ["widgets"]', "cannot require itself"),
        (MINIMAL + "webhook_inbox = 1", "webhook_inbox must be true or false"),
        (MINIMAL + "retention_notice = 3", "retention_notice must be text"),
        (MINIMAL + 'colour = "blue"', "unknown key colour"),
        (MINIMAL + '[permissions]\n"donations:gift.read" = "x"', "must start with widgets:"),
        (MINIMAL + '[permissions]\n"widgets:read" = "x"', "plugin:resource.action"),
        (MINIMAL + '[permissions]\n"widgets:widget.read" = ""', "needs a description"),
        (MINIMAL + "[settings]\ngreeting = 1", "setting greeting must be a table"),
        (MINIMAL + "[settings.greeting]\nsecret = true", "setting greeting needs a description"),
        (MINIMAL + '[settings.greeting]\ndescription = "x"\nsecret = 1', "true or false"),
        (MINIMAL + '[settings.greeting]\ndescription = "x"\nlength = 4', "unknown key length"),
        (MINIMAL + '[preset_roles]\n"Reader" = "widgets:widget.read"', "must be a list"),
        (MINIMAL + '[preset_roles]\n"Reader" = ["widgets:widget.read"]', "not a core Permission"),
        (MINIMAL + 'requested_permissions = "core:contact.read"', "must be a list"),
        (MINIMAL + 'requested_permissions = ["contact.read"]', "plugin:resource.action"),
        (MINIMAL + 'requested_permissions = ["core:everything.do"]', "no core Permission"),
        (MINIMAL + 'requested_permissions = ["widgets:widget.read"]', "does not declare it"),
        (MINIMAL + 'requested_permissions = ["donations:gift.read"]', "does not require"),
    ],
)
def test_an_invalid_manifest_is_refused_with_a_clear_message(text: str, problem: str) -> None:
    with pytest.raises(InvalidManifestError, match=problem):
        parse_manifest(text)


def test_a_refusal_lists_every_problem_at_once() -> None:
    with pytest.raises(InvalidManifestError) as refusal:
        parse_manifest('name = "Widgets!"\nkind = "gadget"\ncontract_versions = []')

    assert len(refusal.value.problems) == 3


def test_a_preset_role_may_hold_core_permissions_and_the_plugins_own() -> None:
    manifest = parse_manifest(
        MINIMAL + '[permissions]\n"widgets:widget.read" = "Read widgets"\n'
        '[preset_roles]\n"Reader" = ["widgets:widget.read", "core:contact.read"]'
    )

    assert manifest.preset_roles["Reader"] == ("widgets:widget.read", "core:contact.read")


def test_a_plugin_requests_core_permissions_and_those_of_plugins_it_requires() -> None:
    manifest = parse_manifest(
        'name = "syncer"\nkind = "integration"\ncontract_versions = [1]\n'
        'requires = ["donations"]\n'
        'requested_permissions = ["core:contact.read", "donations:gift.read"]'
    )

    assert manifest.requested_permissions == ("core:contact.read", "donations:gift.read")
    assert manifest.permissions == {}


@pytest.mark.parametrize(
    "text",
    [
        'name = "syncer"\nkind = "integration"\ncontract_versions = [1]\n'
        'requires = [["donations"]]\nrequested_permissions = ["donations:gift.read"]',
        'name = ["syncer"]\nkind = "integration"\ncontract_versions = [1]\n'
        'requested_permissions = ["core:contact.read"]',
        'name = {plugin = "syncer"}\nkind = "integration"\ncontract_versions = [1]\n'
        'permissions = []\nrequested_permissions = ["syncer:sync.run"]',
    ],
)
def test_malformed_fields_beside_requested_permissions_still_give_a_clear_refusal(
    text: str,
) -> None:
    with pytest.raises(InvalidManifestError):
        parse_manifest(text)
