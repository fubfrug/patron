"""The CI manifest check: `check_plugin_manifests` validates each plugin's `plugin.toml`."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

WIDGETS_MANIFEST = str(Path(__file__).parent / "widgets_plugin" / "plugin.toml")


def test_a_valid_manifest_passes(capsys: pytest.CaptureFixture[str]) -> None:
    call_command("check_plugin_manifests", WIDGETS_MANIFEST)

    assert "widgets_plugin/plugin.toml: valid" in capsys.readouterr().out


def test_an_invalid_manifest_fails_the_check(tmp_path: Path) -> None:
    broken = tmp_path / "plugin.toml"
    broken.write_text('name = "broken"\nkind = "gadget"\ncontract_versions = [1]')

    with pytest.raises(CommandError, match="kind must be one of"):
        call_command("check_plugin_manifests", WIDGETS_MANIFEST, str(broken))


def test_a_manifest_the_running_core_cannot_start_fails_the_check(tmp_path: Path) -> None:
    future = tmp_path / "plugin.toml"
    future.write_text('name = "future"\nkind = "feature"\ncontract_versions = [7]')

    with pytest.raises(CommandError, match="supports Plugin contract versions 7"):
        call_command("check_plugin_manifests", str(future))


def test_a_missing_manifest_fails_the_check(tmp_path: Path) -> None:
    with pytest.raises(CommandError, match="No such file"):
        call_command("check_plugin_manifests", str(tmp_path / "plugin.toml"))
