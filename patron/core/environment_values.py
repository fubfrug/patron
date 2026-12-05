"""How Patron reads one value from its environment variables.

The settings modules use these at startup. This module imports no models, so
`patron/settings.py` can import it.
"""

from __future__ import annotations

from collections.abc import Mapping


def environment_flag(environment: Mapping[str, str], name: str) -> bool:
    """Return True only when the variable is set to "true", in any case."""
    return environment.get(name, "false").lower() == "true"


def required_value(environment: Mapping[str, str], name: str, feature: str) -> str:
    """Return the variable without spaces at either end.

    Raises:
        ValueError: the variable is unset or blank. The message names `feature`, such as
            "LDAP sign-in", so the operator knows which setting stopped startup.
    """
    value = environment.get(name, "").strip()
    if not value:
        raise ValueError(f"{feature} needs {name}.")
    return value
