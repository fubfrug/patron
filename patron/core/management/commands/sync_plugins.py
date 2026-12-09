"""`sync_plugins`: bring each installed plugin's preset Roles up to date after an upgrade.

`deploy/start.sh` runs it at every start, after `migrate`. When an upgrade adds a Permission
to a preset that an Admin cloned, it leaves a notice for the Admin. It acts as the named
system actor, like `migrate`.
"""

from __future__ import annotations

import logging

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from patron.core.audit_actor import PLUGIN_SYNC_ACTOR, audited_transaction
from patron.core.plugin_lifecycle import sync_preset_roles
from patron.core.plugin_registry import installed_manifests

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Syncs every installed plugin. One plugin's failure does not stop the others."""

    help = "Update the preset Roles of installed plugins to match their manifests."

    def handle(self, *args: object, **options: object) -> None:
        for manifest in installed_manifests():
            try:
                with audited_transaction(PLUGIN_SYNC_ACTOR):
                    sync_preset_roles(manifest)
            except ValidationError as error:
                logger.error(f"Could not update the preset Roles of {manifest.name}: {error}")
                continue
            self.stdout.write(f"Updated the preset Roles of {manifest.name}.")
