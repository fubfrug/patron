"""Invitations: the only way to create a local account.

An Admin invites an email address through `Crm.invite`. The invitee gets an email with a
single-use link that expires after `INVITATION_LIFETIME`. Following the link, they choose a
password, and the account they create has their email address as its username.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from patron.core.audit_actor import audited_transaction, user_actor
from patron.core.models import Invitation

INVITATION_LIFETIME = timedelta(days=7)


class InvitationNotFoundError(Exception):
    """No open invitation matches the token: it is wrong, used, or expired."""


def new_token() -> tuple[str, str]:
    """Return a new random token for an invitation link, and the hash the table keeps."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def send_invitation_email(email: str, link: str) -> None:
    days = INVITATION_LIFETIME.days
    body = (
        "You are invited to create an account on Patron.\n\n"
        f"Open this link to choose your password:\n{link}\n\n"
        f"The link works once and expires in {days} days."
    )
    send_mail("Your invitation to Patron", body, None, [email])


def open_invitation(token: str) -> Invitation:
    """Return the open invitation for a link's token, or raise `InvitationNotFoundError`."""
    oldest_open = timezone.now() - INVITATION_LIFETIME
    invitation = Invitation.objects.filter(
        token_hash=hash_token(token), accepted_at__isnull=True, invited_at__gt=oldest_open
    ).first()
    if invitation is None:
        raise InvitationNotFoundError
    return invitation


def accept_invitation(token: str, password: str) -> User:
    """Create the invitee's local account and close the invitation, in one transaction.

    The audit row for the closed invitation names the new user as its actor.
    """
    with transaction.atomic():
        invitation = open_invitation(token)
        # Lock the row and check again, so two tabs can't both use one link.
        invitation = Invitation.objects.select_for_update().get(pk=invitation.pk)
        if invitation.accepted_at is not None:
            raise InvitationNotFoundError
        user = User.objects.create_user(
            username=invitation.email, email=invitation.email, password=password
        )
        with audited_transaction(user_actor(user)):
            invitation.accepted_at = timezone.now()
            invitation.save(update_fields=["accepted_at"])
    return user
