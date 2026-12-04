"""Discovery: the core finds plugins by entry point and refuses one that cannot start."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest
from django.db import connection

from patron.core.crm import Crm
from patron.core.plugin_discovery import (
    ENTRY_POINT_GROUP,
    PLUGIN_CONTRACT_VERSION,
    discover_plugins,
    feature_plugin_apps,
    installed_plugin_names,
)

GOOD_MANIFEST = """
name = "{name}"
kind = "{kind}"
contract_versions = {versions}
"""


MakePackage = Callable[..., EntryPoint]


def entry_point(name: str, module: str) -> EntryPoint:
    return EntryPoint(name=name, value=module, group=ENTRY_POINT_GROUP)


@pytest.fixture
def make_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MakePackage:
    """Write a throwaway plugin package on the import path and return its entry point."""
    monkeypatch.syspath_prepend(str(tmp_path))

    def make(module: str, manifest: str | None, name: str | None = None) -> EntryPoint:
        parts = module.split(".")
        package = tmp_path.joinpath(*parts)
        package.mkdir(parents=True)
        # Discovery must never run a plugin's code, so importing any of these packages fails.
        for depth in range(1, len(parts) + 1):
            init = tmp_path.joinpath(*parts[:depth], "__init__.py")
            init.write_text("raise RuntimeError('discovery ran plugin code')")
        if manifest is not None:
            (package / "plugin.toml").write_text(manifest)
        return entry_point(name or module, module)

    return make


def good(name: str, kind: str = "feature", versions: str = "[1]") -> str:
    return GOOD_MANIFEST.format(name=name, kind=kind, versions=versions)


def test_the_widgets_plugin_is_discovered_and_accepted() -> None:
    [widgets] = discover_plugins([entry_point("widgets", "tests.widgets_plugin")])

    assert widgets.name == "widgets"
    assert widgets.refusal == ""
    assert widgets.manifest is not None
    assert widgets.manifest.kind == "feature"
    assert widgets.first_party is False


def test_an_installed_feature_plugin_becomes_a_django_app(make_package: MakePackage) -> None:
    plugins = discover_plugins(
        [
            make_package("gizmos", good("gizmos")),
            make_package("syncer", good("syncer", kind="integration")),
            make_package("broken", "name = "),
        ]
    )

    assert feature_plugin_apps(plugins, {"gizmos", "syncer", "broken"}) == ["gizmos"]


def test_a_third_party_feature_plugin_stays_unloaded_until_an_admin_installs_it(
    make_package: MakePackage,
) -> None:
    plugins = discover_plugins([make_package("gizmos", good("gizmos"))])

    assert feature_plugin_apps(plugins, installed_names=set()) == []


def test_a_first_party_feature_plugin_loads_before_it_is_installed() -> None:
    [first_party] = discover_plugins([entry_point("widgets", "tests.widgets_plugin")])
    shipped = replace(first_party, module="patron.widgets")

    assert feature_plugin_apps([shipped], installed_names=set()) == ["patron.widgets"]


def test_discovery_finds_a_nested_package_without_running_its_parents(
    make_package: MakePackage,
) -> None:
    [nested] = discover_plugins([make_package("vendor.gizmos", good("gizmos"), name="gizmos")])

    assert nested.refusal == ""
    assert nested.module == "vendor.gizmos"


def test_startup_reads_the_names_of_installed_plugins(admin_crm: Crm) -> None:
    admin_crm.install_plugin("widgets", accept_full_access=True)

    with connection.cursor() as cursor:
        assert installed_plugin_names(cursor) == {"widgets"}


def test_startup_reads_no_installed_plugins_before_the_first_migration(db: None) -> None:
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE installed_plugins RENAME TO installed_plugins_hidden")
        assert installed_plugin_names(cursor) == frozenset()


def test_an_invalid_manifest_stops_the_plugin_with_a_clear_message(
    make_package: MakePackage, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.ERROR)

    [broken] = discover_plugins([make_package("broken", 'name = "broken"\nkind = "gadget"')])

    assert broken.manifest is None
    assert "kind must be one of feature, integration" in broken.refusal
    assert "contract_versions is required" in broken.refusal
    assert "The plugin broken will not start" in caplog.text
    assert "kind must be one of" in caplog.text


def test_a_plugin_with_no_manifest_is_refused(make_package: MakePackage) -> None:
    [bare] = discover_plugins([make_package("bare", None)])

    assert "has no plugin.toml" in bare.refusal


def test_a_plugin_whose_package_is_missing_is_refused() -> None:
    [ghost] = discover_plugins([entry_point("ghost", "no_such_package_anywhere")])

    assert "cannot find the package no_such_package_anywhere" in ghost.refusal


def test_a_manifest_name_must_match_the_entry_point_name(make_package: MakePackage) -> None:
    [renamed] = discover_plugins([make_package("gizmos", good("gadgets"))])

    assert "names itself gadgets" in renamed.refusal


def test_a_second_plugin_with_a_taken_name_is_refused(make_package: MakePackage) -> None:
    first = make_package("gizmos", good("gizmos"))
    second = make_package("gizmos_copy", good("gizmos"), name="gizmos")

    accepted, duplicate = discover_plugins([first, second])

    assert accepted.refusal == ""
    assert "Another plugin already uses the name gizmos" in duplicate.refusal


@pytest.mark.parametrize(
    ("core_version", "plugin_versions", "accepted"),
    [
        (1, "[1]", True),
        (1, "[2]", False),
        (3, "[3]", True),
        (3, "[2]", True),
        (3, "[1]", False),
        (3, "[1, 2]", True),
        (3, "[4, 5]", False),
    ],
)
def test_the_core_supports_its_contract_version_and_the_one_before(
    make_package: MakePackage, core_version: int, plugin_versions: str, accepted: bool
) -> None:
    [plugin] = discover_plugins(
        [make_package("gizmos", good("gizmos", versions=plugin_versions))],
        contract_version=core_version,
    )

    assert (plugin.refusal == "") is accepted
    if not accepted:
        assert f"supports Plugin contract versions {plugin_versions[1:-1]}" in plugin.refusal
        assert f"this Patron runs version {core_version}" in plugin.refusal


def test_the_running_core_is_on_contract_version_1() -> None:
    assert PLUGIN_CONTRACT_VERSION == 1


def test_a_plugin_inside_the_patron_package_is_first_party() -> None:
    [core_shipped] = discover_plugins([entry_point("core_shipped", "patron.core")])

    assert core_shipped.first_party is True
