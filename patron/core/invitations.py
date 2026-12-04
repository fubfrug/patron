"""Invitations: the only way to create a local account.

An Admin invites an email address through `Crm.invite`. The invitee gets an email with a
single-use link that expires after `INVITATION_LIFETIME`. Following the link, they choose a
password, and the account they create has their email address as its username.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q, QuerySet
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
    return _first_open_invitation(Invitation.objects.all(), token)


def accept_invitation(token: str, password: str) -> User:
    """Create the invitee's local account and close the invitation, in one transaction.

    The invitation row stays locked until the transaction ends, so two tabs can't both use
    one link. The audit row for the closed invitation names the new user as its actor.
    """
    password_hash = make_password(password)
    with transaction.atomic():
        invitation = _first_open_invitation(Invitation.objects.select_for_update(), token)
        user = User.objects.create(
            username=invitation.email, email=invitation.email, password=password_hash
        )
        close_invitation(invitation, user)
    return user


def close_invitation(invitation: Invitation, user: User) -> None:
    """Mark an invitation used. Its audit row names the new user as the actor."""
    with audited_transaction(user_actor(user)):
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at"])


def normalized_email(email: str) -> str:
    """Return the form of an address that Invitations and account usernames use."""
    return email.strip().lower()


def refuse_address_unfit_for_account(email: str) -> None:
    """Refuse an address that has an account, or that is too long to become a username."""
    username_length = User._meta.get_field("username").max_length
    if len(email) > username_length:
        message = f"This address is too long. It must be {username_length} characters or fewer."
        raise ValidationError({"email": message})
    if User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exists():
        raise ValidationError({"email": "This address already has an account."})


def open_invitations(invitations: QuerySet[Invitation]) -> QuerySet[Invitation]:
    """Narrow `invitations` to the ones still open: not accepted and not expired."""
    oldest_open = timezone.now() - INVITATION_LIFETIME
    return invitations.filter(accepted_at__isnull=True, invited_at__gt=oldest_open)


def _first_open_invitation(invitations: QuerySet[Invitation], token: str) -> Invitation:
    invitation = open_invitations(invitations).filter(token_hash=hash_token(token)).first()
    if invitation is None:
        raise InvitationNotFoundError
    return invitation
