"""The Plugin contract: everything from the core that a Feature plugin may import.

A plugin shipped in this repository imports the core only from here. `import-linter` holds
the Donations plugin to that rule, so a change inside the core can't break a plugin without
changing this module. See `docs/plugins.md` for each extension point.
"""

from __future__ import annotations

from patron.core.commands import Command, register_command
from patron.core.contact_matching import MatchResult
from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors
from patron.core.import_targets import (
    CONTACTS_TARGET,
    ImportedRecord,
    ImportTarget,
    register_import_target,
)
from patron.core.key_figures import Figure, KeyFigure, register_key_figure
from patron.core.permissions import PermissionDeniedError
from patron.core.plugin_audit import attach_audit_trigger, refuse_delete_trigger
from patron.core.plugin_handlers import register_erase_handler, register_merge_handler
from patron.core.plugin_panels import Panel, register_panel
from patron.core.record_lookup import ContactNotFoundError, NotFoundError, find_record
from patron.core.site_navigation import MenuPage, register_menu_page

__all__ = [
    "CONTACTS_TARGET",
    "Command",
    "ContactNotFoundError",
    "ContactRecord",
    "Crm",
    "Figure",
    "ImportTarget",
    "ImportedRecord",
    "KeyFigure",
    "MatchResult",
    "MenuPage",
    "NotFoundError",
    "Panel",
    "PermissionDeniedError",
    "attach_audit_trigger",
    "find_record",
    "refuse_delete_trigger",
    "register_command",
    "register_erase_handler",
    "register_import_target",
    "register_key_figure",
    "register_menu_page",
    "register_merge_handler",
    "register_panel",
    "save_or_add_errors",
]
