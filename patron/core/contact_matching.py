"""Matching: which existing Contacts the details of a person or organization point to.

`Crm.find_or_suggest` is the only caller. It checks the Permission, opens the transaction, and
creates the Contact. This module holds the rules that decide the outcome:

- One Contact with the same email, compared in normalized form, is a match.
- The same name with the same ZIP, or the same phone, is only a suggestion. So is an email
  that several Contacts share. Staff decide each suggestion.
- A name alone is neither.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from django.db import connection
from django.db.models import F, Func, Q, QuerySet, Value
from django.db.models.functions import Left, Lower, Right, Trim

from patron.core.contact_record import ContactRecord
from patron.core.contact_search import digits_of
from patron.core.invitations import normalized_email
from patron.core.models import Contact, SuggestedMatch

# The digits of a ZIP that count. "76104-2231" and "76104" are the same ZIP.
ZIP_DIGITS = 5

# The trailing digits of a phone number that count, so "+1 817 555 0100" is "(817) 555-0100".
PHONE_DIGITS = 10

# A phone with fewer digits than this is too short to tell two people apart.
MINIMUM_PHONE_DIGITS = 7

# The key of the PostgreSQL advisory lock that lets one `find_or_suggest` run at a time, so two
# arrivals of the same new donor can't both create a Contact.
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


def visible_reason(match: SuggestedMatch, hidden_fields: frozenset[str]) -> str:
    if REASON_FIELDS[match.reason] & hidden_fields:
        return UNEXPLAINED_REASON
    return match.get_reason_display()


def lock_matching() -> None:
    """Wait until no other transaction is matching. The lock ends with the transaction."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [MATCHING_LOCK_KEY])


def candidates(fields: Mapping[str, object]) -> Candidates:
    """Find the existing Contacts the details match or resemble."""
    same_email = list(_same_email(fields)[:2])
    if len(same_email) == 1:
        return Candidates(matched=same_email[0], suggested={})
    suggested: dict[int, str] = {}
    for reason, contacts in (
        (Reason.EMAIL, _same_email(fields)),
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
    absorbed_matches = SuggestedMatch.objects.filter(
        Q(contact_id=absorbed_id) | Q(matched_contact_id=absorbed_id)
    )
    for match in absorbed_matches:
        other_id = match.matched_contact_id if match.contact_id == absorbed_id else match.contact_id
        kept_copy = _pair(kept_id, other_id).first()
        if other_id == kept_id or kept_copy is not None:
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
        Q(contact_id=first_id, matched_contact_id=second_id)
        | Q(contact_id=second_id, matched_contact_id=first_id)
    )


def _carry_rejection(match: SuggestedMatch, kept_copy: SuggestedMatch | None) -> None:
    if kept_copy is None or match.status != SuggestedMatch.Status.REJECTED:
        return
    kept_copy.status = SuggestedMatch.Status.REJECTED
    kept_copy.save(update_fields=["status"])


def _same_email(fields: Mapping[str, object]) -> QuerySet[Contact]:
    email = normalized_email(_text(fields, "email"))
    if not email:
        return Contact.objects.none()
    contacts = Contact.objects.annotate(email_key=Lower(Trim("email")))
    return contacts.filter(email_key=email).order_by("pk")


def _same_name_and_zip(fields: Mapping[str, object]) -> QuerySet[Contact]:
    name = _name_key(_text(fields, "name"))
    zip_code = _zip_key(_text(fields, "postal_code"))
    if not name or not zip_code:
        return Contact.objects.none()
    contacts = Contact.objects.annotate(
        name_key=Lower(Trim(_single_spaced("name"))),
        zip_key=Left(digits_of("postal_code"), ZIP_DIGITS),
    )
    return contacts.filter(name_key=name, zip_key=zip_code)


def _same_phone(fields: Mapping[str, object]) -> QuerySet[Contact]:
    phone = _phone_key(_text(fields, "phone"))
    if not phone:
        return Contact.objects.none()
    contacts = Contact.objects.annotate(phone_key=Right(digits_of("phone"), PHONE_DIGITS))
    return contacts.filter(phone_key=phone)


def _name_key(name: str) -> str:
    """Return a name in the form matching compares: lowercase, with single spaces."""
    return " ".join(name.split()).lower()


def _zip_key(postal_code: str) -> str:
    """Return a ZIP's first five digits, or "" when it has fewer than five."""
    digits = re.sub(r"\D", "", postal_code)
    if len(digits) < ZIP_DIGITS:
        return ""
    return digits[:ZIP_DIGITS]


def _phone_key(phone: str) -> str:
    """Return a phone's last ten digits, or "" when it has too few digits to compare."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) < MINIMUM_PHONE_DIGITS:
        return ""
    return digits[-PHONE_DIGITS:]


def _single_spaced(field_name: str) -> Func:
    """The field's value with each run of whitespace made one space, computed in PostgreSQL."""
    return Func(F(field_name), Value(r"\s+"), Value(" "), Value("g"), function="regexp_replace")


def _text(fields: Mapping[str, object], name: str) -> str:
    return str(fields.get(name) or "")
