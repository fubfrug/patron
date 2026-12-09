"""`check_plugin_manifests`: the CI check that every plugin's `plugin.toml` is valid.

CI passes it every `plugin.toml` in the repository. A manifest fails when it breaks a rule,
or when the running core's Plugin contract range excludes it.
"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from patron.core.plugin_discovery import contract_refusal
from patron.core.plugin_manifest import InvalidManifestError, load_manifest


class Command(BaseCommand):
    """Checks every given manifest and reports all failures together."""

    help = "Check plugin.toml files. Example: check_plugin_manifests plugins/*/plugin.toml"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("paths", nargs="+", type=Path, help="The plugin.toml files.")

    def handle(self, *args: object, **options: list[Path]) -> None:
        failures = [
            f"{path}: {problem}" for path in options["paths"] if (problem := _problem(path))
        ]
        if failures:
            raise CommandError("\n".join(failures))
        for path in options["paths"]:
            self.stdout.write(f"{path}: valid")


def _problem(path: Path) -> str:
    """Return why the manifest fails, or "" when it passes."""
    try:
        manifest = load_manifest(path)
    except (InvalidManifestError, OSError) as error:
        return str(error)
    return contract_refusal(manifest)
