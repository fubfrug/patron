"""Matching: which existing Contacts the details of a person or organization point to.

`Crm.find_or_suggest` and the new Contact page's check, through `Crm`, are the callers. `Crm`
checks the Permission, opens the transaction, and creates the Contact. This module holds the
rules that decide the outcome:

- One Contact with the same email is a match. `contact_keys` says what counts as the same.
- The same name with the same ZIP, or the same phone, is only a suggestion. So is an email
  that several Contacts share. Staff decide each suggestion.
- A name alone is neither.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from django.db import connection
from django.db.models import F, Func, QuerySet, Value

from patron.core.contact_keys import Operand, email_key, name_key, phone_key, zip_key
from patron.core.contact_record import ContactRecord
from patron.core.models import Contact, SuggestedMatch

# The key of the PostgreSQL advisory lock that matching and merging take. One `find_or_suggest`
# runs at a time, so two arrivals of the same new donor can't both create a Contact. A merge
# waits too, so it can't delete a Contact that matching has just picked.
MATCHING_LOCK_KEY = 7_311_001

Reason = SuggestedMatch.Reason

# The Contact fields each reason compares. A reader who may not see one of them is told only
# that the pair may match, so the reason can't reveal a Sensitive value.
REASON_FIELDS = {
    Reason.EMAIL: frozenset({"email"}),
    Reason.NAME_AND_ZIP: frozenset({"name", "postal_code"}),
    Reason.PHONE: frozenset({"phone"}),
}
UNEXPLAINED_REASON = "Possible match"


class MatchOutcome(StrEnum):
    """What `find_or_suggest` did with the details it was given."""

    MATCHED = "matched"
    CREATED = "created"
    SUGGESTED = "suggested"


@dataclass(frozen=True)
class MatchResult:
    contact: ContactRecord
    outcome: MatchOutcome


@dataclass(frozen=True)
class SuggestedMatchRecord:
    """One Suggested match waiting for staff, with each Contact as the reader may see it."""

    id: int
    contact: ContactRecord
    matched_contact: ContactRecord
    reason: str

    @property
    def pair(self) -> tuple[ContactRecord, ContactRecord]:
        """The new Contact, then the existing one it resembles."""
        return (self.contact, self.matched_contact)


@dataclass(frozen=True)
class Candidates:
    """What the details point to: one matched Contact, or Contacts to suggest with a reason."""

    matched: Contact | None
    suggested: dict[int, str]

    def reasons(self) -> dict[int, str]:
        """Return every Contact the details point to, by id, with its reason."""
        if self.matched is not None:
            return {self.matched.pk: Reason.EMAIL}
        return dict(self.suggested)


def reason_label(reason: str, hidden_fields: frozenset[str]) -> str:
    """Return the reason as staff read it.

    A reason that compares a field the reader may not see reads only "Possible match", so it
    can't reveal a Sensitive value.
    """
    if REASON_FIELDS[reason] & hidden_fields:
        return UNEXPLAINED_REASON
    return Reason(reason).label


def lock_matching() -> None:
    """Wait until no other transaction is matching or merging. The lock ends with the transaction.

    Take it first in the transaction, before any Contact lock, so two holders can't deadlock.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [MATCHING_LOCK_KEY])


def candidates(fields: Mapping[str, object]) -> Candidates:
    """Find the existing Contacts the details match or resemble."""
    same_email = list(_same_email(fields))
    if len(same_email) == 1:
        return Candidates(matched=same_email[0], suggested={})
    suggested = {contact.pk: Reason.EMAIL for contact in same_email}
    for reason, contacts in (
        (Reason.NAME_AND_ZIP, _same_name_and_zip(fields)),
        (Reason.PHONE, _same_phone(fields)),
    ):
        for contact_id in contacts.values_list("pk", flat=True):
            suggested.setdefault(contact_id, reason)
    return Candidates(matched=None, suggested=suggested)


def suggest(contact_id: int, suggested: Mapping[int, str]) -> None:
    """Record a Suggested match between the new Contact and each suggested Contact."""
    SuggestedMatch.objects.bulk_create(
        SuggestedMatch(contact_id=contact_id, matched_contact_id=matched_id, reason=reason)
        for matched_id, reason in suggested.items()
    )


def move_suggested_matches(kept_id: int, absorbed_id: int) -> None:
    """In a merge, give the absorbed Contact's Suggested matches to the kept Contact.

    A match between the two Contacts is done with, so it is deleted. A match that would copy
    one the kept Contact already has is deleted too, but a rejection carries over first, so a
    pair staff rejected is never suggested again.
    """
    for match in SuggestedMatch.objects.filter(SuggestedMatch.involving(absorbed_id)):
        other_id = match.matched_contact_id if match.contact_id == absorbed_id else match.contact_id
        if other_id == kept_id:
            match.delete()
            continue
        kept_copy = _pair(kept_id, other_id).first()
        if kept_copy is not None:
            match.delete()
            _carry_rejection(match, kept_copy)
            continue
        if match.contact_id == absorbed_id:
            match.contact_id = kept_id
        else:
            match.matched_contact_id = kept_id
        match.save(update_fields=["contact", "matched_contact"])


def _pair(first_id: int, second_id: int) -> QuerySet[SuggestedMatch]:
    """The Suggested match between two Contacts, whichever way round it was recorded."""
    return SuggestedMatch.objects.filter(
        SuggestedMatch.involving(first_id), SuggestedMatch.involving(second_id)
    )


def _carry_rejection(match: SuggestedMatch, kept_copy: SuggestedMatch) -> None:
    if match.status != SuggestedMatch.Status.REJECTED:
        return
    kept_copy.status = SuggestedMatch.Status.REJECTED
    kept_copy.save(update_fields=["status"])


def _same_email(fields: Mapping[str, object]) -> QuerySet[Contact]:
    return _same_key(fields, email_key, "email").order_by("pk")


def _same_name_and_zip(fields: Mapping[str, object]) -> QuerySet[Contact]:
    return _same_key(fields, name_key, "name") & _same_key(fields, zip_key, "postal_code")


def _same_phone(fields: Mapping[str, object]) -> QuerySet[Contact]:
    return _same_key(fields, phone_key, "phone")


def _same_key(
    fields: Mapping[str, object], key: Callable[[Operand], Func], field_name: str
) -> QuerySet[Contact]:
    """The Contacts whose field has the same key as the given value. A NULL key matches none."""
    given = Value(str(fields.get(field_name) or ""))
    return Contact.objects.alias(stored=key(F(field_name))).filter(stored=key(given))
