"""Sign-in through a directory: the external identity record and who it admits.

OIDC and LDAP each sit behind an outgoing port that produces one `ExternalIdentity`.
`sign_in_external` decides whether that identity may sign in and returns its user. On every
sign-in, `map_directory_groups` sets the user's membership of each directory-managed Group.

An identity may sign in when a mapped directory group names it, or when its address holds an
open Invitation. An account admitted by Invitation keeps working without a mapped group.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, QuerySet

from patron.core.audit_actor import DIRECTORY_ACTOR, audited_transaction, user_actor
from patron.core.invitations import (
    close_invitation,
    normalized_email,
    open_invitations,
    refuse_address_unfit_for_account,
)
from patron.core.ldap_settings import LDAP_SCHEMES
from patron.core.models import ExternalAccount, Group, Invitation

NOT_ADMITTED = (
    "Your address is not invited to Patron, and none of your directory groups gives access."
    " Ask an Admin to invite you."
)


@dataclass(frozen=True)
class ExternalIdentity:
    """Who a directory says is signing in.

    `issuer` and `subject` together name the person for good; an email address can change.
    `directory_groups` holds the names the directory gives the person's groups. `mfa` says
    whether the directory reports that the person passed multi-factor authentication.
    """

    issuer: str
    subject: str
    email: str
    email_verified: bool
    directory_groups: frozenset[str]
    mfa: bool


class SignInRefusedError(PermissionDenied):
    """The directory identity may not sign in to Patron. Pages answer 403 with the reason."""


def sign_in_external(identity: ExternalIdentity) -> User:
    """Return the user this identity signs in as, or raise `SignInRefusedError`.

    Group membership is updated before the final check and stays updated even when the
    sign-in is refused, so access a directory took away is gone at once.
    """
    with transaction.atomic():
        account = _existing_account(identity) or _admit_new_account(identity)
        granted = map_directory_groups(account.user, identity.directory_groups)
    if not account.user.is_active:
        raise SignInRefusedError("This account is turned off.")
    if not granted and not account.admitted_by_invitation:
        raise SignInRefusedError(NOT_ADMITTED)
    return account.user


def is_ldap_account(user: User) -> bool:
    """Return whether the user signs in through LDAP. An LDAP issuer is the directory's URL."""
    is_ldap = Q()
    for scheme in LDAP_SCHEMES:
        is_ldap |= Q(issuer__startswith=scheme)
    return ExternalAccount.objects.filter(is_ldap, user=user).exists()


def map_directory_groups(user: User, directory_groups: Collection[str]) -> list[Group]:
    """Make the user a member of exactly the directory-managed Groups their groups map to.

    This is the one place that maps directory groups to Groups. Groups with no directory
    groups are left alone. Returns the Groups the directory grants.
    """
    managed = Group.objects.exclude(directory_groups=[])
    granted = list(_groups_mapping(directory_groups))
    with audited_transaction(DIRECTORY_ACTOR):
        for group in managed.exclude(pk__in=[group.pk for group in granted]):
            group.members.remove(user)
        for group in granted:
            group.members.add(user)
    return granted


def _groups_mapping(directory_groups: Collection[str]) -> QuerySet[Group]:
    return Group.objects.filter(directory_groups__overlap=list(directory_groups))


def _existing_account(identity: ExternalIdentity) -> ExternalAccount | None:
    accounts = ExternalAccount.objects.select_for_update().select_related("user")
    return accounts.filter(issuer=identity.issuer, subject=identity.subject).first()


def _admit_new_account(identity: ExternalIdentity) -> ExternalAccount:
    """Create the user for a first sign-in, if a mapped group or an Invitation admits them."""
    email = normalized_email(identity.email)
    invitation = _open_invitation(identity, email)
    if invitation is None and not _groups_mapping(identity.directory_groups).exists():
        raise SignInRefusedError(NOT_ADMITTED)
    try:
        refuse_address_unfit_for_account(email)
    except ValidationError as error:
        raise SignInRefusedError(" ".join(error.messages)) from error
    user = User.objects.create_user(username=email, email=email)
    if invitation is not None:
        close_invitation(invitation, user)
    with audited_transaction(user_actor(user)):
        return ExternalAccount.objects.create(
            user=user,
            issuer=identity.issuer,
            subject=identity.subject,
            admitted_by_invitation=invitation is not None,
        )


def _open_invitation(identity: ExternalIdentity, email: str) -> Invitation | None:
    """Return the open Invitation for the address, if the directory verified the address.

    The sign-in uses up an Invitation even when a mapped group also admits the person, so
    their access survives leaving the group, and the link can't make a second account.
    """
    if not identity.email_verified:
        return None
    invitations = open_invitations(Invitation.objects.select_for_update())
    return invitations.filter(email=email).first()
