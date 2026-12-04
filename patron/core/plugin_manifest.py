"""The Plugin manifest: read a plugin's `plugin.toml` and refuse one that is not valid.

This module imports nothing from Django's app registry, so settings can call it while they
build `INSTALLED_APPS`.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from patron.core.permissions import CORE_PLUGIN, NAME_PART, PERMISSION_NAME
from patron.core.permissions import PERMISSIONS as CORE_PERMISSIONS

MANIFEST_FILE = "plugin.toml"
FEATURE_KIND = "feature"
PLUGIN_KINDS = (FEATURE_KIND, "integration")

# A plugin name is also its Permissions' prefix and its entry point name.
PLUGIN_NAME = re.compile(NAME_PART)
RESERVED_NAMES = frozenset({CORE_PLUGIN})

KNOWN_KEYS = frozenset(
    {
        "name",
        "kind",
        "contract_versions",
        "requires",
        "requested_permissions",
        "permissions",
        "settings",
        "webhook_inbox",
        "retention_notice",
        "preset_roles",
    }
)
KNOWN_SETTING_KEYS = frozenset({"description", "secret"})


class InvalidManifestError(ValueError):
    """A `plugin.toml` that the core refuses. The message lists every problem."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Invalid plugin.toml: " + "; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class PluginSetting:
    """One setting a plugin declares. A secret setting is never shown again once saved."""

    description: str
    secret: bool


@dataclass(frozen=True)
class PluginManifest:
    """What a plugin declares in `plugin.toml`."""

    name: str
    kind: str
    contract_versions: tuple[int, ...]
    requires: tuple[str, ...]
    permissions: Mapping[str, str]
    settings: Mapping[str, PluginSetting]
    webhook_inbox: bool
    retention_notice: str
    preset_roles: Mapping[str, tuple[str, ...]]
    # Permissions from the core or a required plugin that the plugin needs an Admin to approve.
    # `permissions` holds the Permissions the plugin itself defines.
    requested_permissions: tuple[str, ...] = ()


def load_manifest(path: Path) -> PluginManifest:
    return parse_manifest(path.read_text(encoding="utf-8"))


def parse_manifest(text: str) -> PluginManifest:
    """Parse and check the text of a `plugin.toml`.

    Raises:
        InvalidManifestError: the text is not TOML, or it breaks a rule. The error lists
            every broken rule, so an author fixes them all in one pass.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise InvalidManifestError([f"it is not valid TOML ({error})"]) from error
    problems = list(_problems(data))
    if problems:
        raise InvalidManifestError(problems)
    return PluginManifest(
        name=data["name"],
        kind=data["kind"],
        contract_versions=tuple(data["contract_versions"]),
        requires=tuple(data.get("requires", [])),
        permissions=dict(data.get("permissions", {})),
        settings={
            key: PluginSetting(setting["description"], setting.get("secret", False))
            for key, setting in data.get("settings", {}).items()
        },
        webhook_inbox=data.get("webhook_inbox", False),
        retention_notice=data.get("retention_notice", ""),
        preset_roles={
            role: tuple(permissions) for role, permissions in data.get("preset_roles", {}).items()
        },
        requested_permissions=tuple(data.get("requested_permissions", [])),
    )


def _problems(data: dict[str, object]) -> Iterator[str]:
    """Yield one plain sentence for each rule the manifest breaks."""
    yield from _unknown_keys(data, KNOWN_KEYS, "")
    yield from _name_problems(data.get("name"))
    if data.get("kind") not in PLUGIN_KINDS:
        yield f"kind must be one of {', '.join(PLUGIN_KINDS)}"
    yield from _contract_problems(data)
    yield from _requires_problems(data.get("requires", []), data.get("name"))
    if not isinstance(data.get("webhook_inbox", False), bool):
        yield "webhook_inbox must be true or false"
    if not isinstance(data.get("retention_notice", ""), str):
        yield "retention_notice must be text"
    yield from _permission_problems(data.get("permissions", {}), data.get("name"))
    yield from _settings_problems(data.get("settings", {}))
    yield from _preset_role_problems(data.get("preset_roles", {}), data.get("permissions", {}))
    yield from _requested_permission_problems(data)


def _unknown_keys(table: Mapping[str, object], known: frozenset[str], where: str) -> Iterator[str]:
    for key in sorted(set(table) - known):
        yield f"unknown key {key}{where}"


def _name_problems(name: object) -> Iterator[str]:
    if name is None:
        yield "name is required"
    elif not isinstance(name, str) or not PLUGIN_NAME.fullmatch(name):
        yield "name must be lowercase letters, digits, and underscores, starting with a letter"
    elif name in RESERVED_NAMES:
        yield f"the name {name} is reserved for Patron itself"


def _contract_problems(data: Mapping[str, object]) -> Iterator[str]:
    if "contract_versions" not in data:
        yield "contract_versions is required"
        return
    versions = data["contract_versions"]
    if not _is_list_of(versions, int) or not versions:
        yield "contract_versions must be a list of whole numbers, such as [1]"


def _requires_problems(requires: object, name: object) -> Iterator[str]:
    if not _is_list_of(requires, str):
        yield "requires must be a list of plugin names"
    elif name in requires:
        yield "a plugin cannot require itself"


def _permission_problems(permissions: object, name: object) -> Iterator[str]:
    if not isinstance(permissions, dict):
        yield "permissions must be a table of Permission names and descriptions"
        return
    for permission, description in permissions.items():
        match = PERMISSION_NAME.fullmatch(permission)
        if match is None:
            yield f"the Permission {permission} must be named plugin:resource.action"
        elif match["plugin"] != name:
            yield f"the Permission {permission} must start with {name}:"
        if not isinstance(description, str) or not description.strip():
            yield f"the Permission {permission} needs a description"


def _settings_problems(settings: object) -> Iterator[str]:
    if not isinstance(settings, dict):
        yield "settings must be a table of settings"
        return
    for key, setting in settings.items():
        if not isinstance(setting, dict):
            yield f"setting {key} must be a table"
            continue
        yield from _unknown_keys(setting, KNOWN_SETTING_KEYS, f" in setting {key}")
        description = setting.get("description")
        if not isinstance(description, str) or not description.strip():
            yield f"setting {key} needs a description"
        if not isinstance(setting.get("secret", False), bool):
            yield f"secret in setting {key} must be true or false"


def _preset_role_problems(preset_roles: object, permissions: object) -> Iterator[str]:
    if not isinstance(preset_roles, dict):
        yield "preset_roles must be a table of Role names and Permission lists"
        return
    grantable = set(CORE_PERMISSIONS) | set(permissions if isinstance(permissions, dict) else {})
    for role, role_permissions in preset_roles.items():
        if not _is_list_of(role_permissions, str):
            yield f"the preset Role {role} must be a list of Permission names"
            continue
        for permission in sorted(set(role_permissions) - grantable):
            yield (
                f"the preset Role {role} holds {permission}, which is not a core Permission"
                " or one this manifest declares"
            )


def _is_list_of(value: object, item_type: type) -> bool:
    """Whether `value` is a list whose items are all `item_type`. A bool is not an int here."""
    if not isinstance(value, list):
        return False
    return all(isinstance(item, item_type) and not isinstance(item, bool) for item in value)


def _requested_permission_problems(data: Mapping[str, object]) -> Iterator[str]:
    """A plugin may request a core Permission, its own, or one of a plugin it requires."""
    requested = data.get("requested_permissions", [])
    if not _is_list_of(requested, str):
        yield "requested_permissions must be a list of Permission names"
        return
    for permission in requested:
        yield from _requested_permission_problem(permission, data)


def _requested_permission_problem(permission: str, data: Mapping[str, object]) -> Iterator[str]:
    match = PERMISSION_NAME.fullmatch(permission)
    owner = match["plugin"] if match else None
    name = data.get("name")
    if match is None:
        yield f"the requested Permission {permission} must be named plugin:resource.action"
    elif owner == CORE_PLUGIN and permission not in CORE_PERMISSIONS:
        yield f"the requested Permission {permission} matches no core Permission"
    elif owner == name and permission not in _table(data.get("permissions")):
        yield f"the requested Permission {permission} is this plugin's, but it does not declare it"
    # A list, not a set: `name` and `requires` may hold unhashable values in a bad manifest.
    elif owner not in [CORE_PLUGIN, name, *_listed(data.get("requires"))]:
        yield f"the requested Permission {permission} belongs to a plugin this one does not require"


def _table(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _listed(value: object) -> list[object]:
    return value if isinstance(value, list) else []
