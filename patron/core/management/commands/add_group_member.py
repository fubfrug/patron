"""`add_group_member`: add a user to a Group from the command line.

This is how an operator makes the first Admin: add them to the Admins Group. It acts as the
named system actor, because there is no signed-in user yet to check a Permission for. Anyone
who can run management commands already controls the database.
"""

from __future__ import annotations

from argparse import ArgumentParser

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from patron.core.audit_actor import COMMAND_LINE_ACTOR, audited_transaction
from patron.core.models import Group


class Command(BaseCommand):
    """Adds one user to one Group, by name. The audit row names the command-line actor."""

    help = "Add a user to a Group. Example: add_group_member Admins maria"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("group", help="The Group's name, such as Admins.")
        parser.add_argument("username")

    def handle(self, *args: object, **options: str) -> None:
        group = _find_or_fail(Group, name=options["group"])
        user = _find_or_fail(User, username=options["username"])
        with audited_transaction(COMMAND_LINE_ACTOR):
            group.members.add(user)
        self.stdout.write(f"Added {user.username} to the Group {group.name}.")


def _find_or_fail[Record: Group | User](model: type[Record], **lookup: str) -> Record:
    try:
        return model.objects.get(**lookup)
    except model.DoesNotExist as error:
        raise CommandError(f"No {model.__name__} matches {lookup}.") from error
