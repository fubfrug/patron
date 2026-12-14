"""Commands: the operations plugins offer, run through the Pipeline by `Crm.perform` (ADR 0006).

A plugin writes each operation, read or write, as a `Command` that names its Permission once.
It registers each Command once, when Django loads it, usually in `AppConfig.ready()`:

    register_command("donations", RecordDonation)

`Crm.perform` runs a Command through the same Pipeline as the core's own operations:

1. Check the Permission.
2. Validate the request, with `validate`.
3. Open a transaction and set the audit actor.
4. Run the handler, `handle`.
6. Commit.

A read runs steps 1 and 4 only. A Command does no merge or erase, so it has no step 5. It has
no step 7 of its own either: a Command reads Contacts only through the `Crm` it is given,
which hides Sensitive fields already, and a plugin's own records hold no Sensitive fields.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, ClassVar

from patron.core.audit_actor import audited_transaction
from patron.core.permissions import permission_prefix

if TYPE_CHECKING:
    from patron.core.crm import Crm

# Each registered Command class, with the plugin that registered it.
_commands: dict[type[Command[object]], str] = {}


class Command[Result]:
    """One operation a plugin offers. Subclass it as a frozen dataclass of the request.

    Attributes:
        permission: The Permission the actor needs, one of the plugin's own.
        writes: Whether the Command changes data. A write is validated, then runs in one
            audited transaction. A read runs only its handler.
    """

    permission: ClassVar[str]
    writes: ClassVar[bool]

    def validate(self, crm: Crm) -> None:
        """Pipeline step 2 of a write: raise `ValidationError` for a bad request.

        It runs before the transaction opens, so it does no writes.
        """

    def handle(self, crm: Crm) -> Result:
        """Pipeline step 4: do the work and return the result."""
        raise NotImplementedError


class UnregisteredCommandError(LookupError):
    """No plugin registered this Command, so the Pipeline refuses to run it."""


def register_command(plugin: str, command: type[Command[object]]) -> None:
    """Offer the Command while the plugin is installed and enabled.

    Raises:
        ValueError: the Command's Permission is not one of the plugin's own. A plugin's own
            Permissions grant nothing while it is disabled, so its Commands stop with it.
    """
    if permission_prefix(command.permission) != plugin:
        raise ValueError(
            f"A {plugin} Command needs a {plugin}: Permission, not {command.permission}."
        )
    _commands[command] = plugin


class CommandOperations:
    """`Crm.perform`, which runs a plugin's Command as the `Crm`'s actor."""

    # `Crm` supplies these two.
    _audit_actor: str
    require: Callable[[str], None]

    def perform[Result](self, command: Command[Result]) -> Result:
        """Run the Command through the Pipeline and return its result.

        Raises:
            UnregisteredCommandError: no plugin registered the Command's class.
            PermissionDeniedError: the actor lacks the Command's Permission.
            ValidationError: a write's request is not valid.
        """
        if type(command) not in _commands:
            raise UnregisteredCommandError(f"No plugin registered {type(command).__name__}.")
        self.require(command.permission)
        if not command.writes:
            return command.handle(self)
        command.validate(self)
        with audited_transaction(self._audit_actor):
            return command.handle(self)
