"""The matching operations of `Crm`: find or suggest a Contact, check a new one, and resolve.

They live here so `crm.py` stays readable. `Crm` mixes them in and supplies the pipeline steps,
so they pass through the same Permission check and audit as every other core operation. The
rules that decide a match are in `contact_matching`.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass

from patron.core import contact_matching
from patron.core.audit_actor import audited_transaction
from patron.core.contact_matching import MatchOutcome, MatchResult, SuggestedMatchRecord
from patron.core.contact_record import ContactRecord, contact_summary
from patron.core.models import Contact, SuggestedMatch
from patron.core.permissions import CONTACT_READ, CONTACT_WRITE
from patron.core.record_lookup import NotFoundError, find_record

# The fields a Suggested match shows of each Contact, when the reader may see them, so staff
# can tell whether the two are the same.
MATCH_FIELDS = ("name", "email", "phone", "street_address", "city", "postal_code")


@dataclass(frozen=True)
class PossibleMatch:
    """An existing Contact that a new Contact's details point to, as the reader may see it."""

    contact: ContactRecord
    reason: str


@dataclass(frozen=True)
class NewContactCheck:
    """The outcome of saving a new Contact with a check first.

    Either `contact` is the new Contact, or it is None and `matches` names each existing
    Contact that staff should check first.
    """

    contact: ContactRecord | None
    matches: tuple[PossibleMatch, ...]


class MatchingOperations:
    """Operations that find which existing Contact some details belong to."""

    # `Crm` supplies these.
    _audit_actor: str
    require: Callable[[str], None]
    _valid_new_contact: Callable[[Mapping[str, object]], Contact]
    _record: Callable[[Contact], ContactRecord]
    _hidden_fields: Callable[[], frozenset[str]]
    add_note: Callable[..., object]
    merge_contacts: Callable[[int, int], None]

    def find_or_suggest(self, fields: Mapping[str, object]) -> MatchResult:
        """Return the Contact these details belong to, creating one when none clearly does.

        See `contact_matching` for the rules. A new Contact that resembles existing ones comes
        back with outcome suggested, and staff then confirm or reject each Suggested match.
        The details are validated as a new Contact's would be, even when they match. Spaces
        around the email are dropped first, as matching ignores them.
        """
        self.require(CONTACT_READ)
        if "email" in fields:
            fields = {**fields, "email": str(fields["email"] or "").strip()}
        contact = self._valid_new_contact(fields)
        with audited_transaction(self._audit_actor):
            contact_matching.lock_matching()
            found = contact_matching.candidates(fields)
            if found.matched is not None:
                return MatchResult(self._record(found.matched), MatchOutcome.MATCHED)
            contact.save()
            contact_matching.suggest(contact.id, found.suggested)
        outcome = MatchOutcome.SUGGESTED if found.suggested else MatchOutcome.CREATED
        return MatchResult(self._record(contact), outcome)

    def create_contact_after_check(
        self,
        fields: Mapping[str, object],
        *,
        first_note: str = "",
        note_sensitive: bool = False,
        checked_ids: Collection[int] = (),
    ) -> NewContactCheck:
        """Create a Contact unless its details point to an existing Contact staff have not checked.

        Staff check the Contacts whose ids are in `checked_ids`. If the details match or
        resemble any other Contact, nothing is saved, and each Contact they point to comes back
        to check first. Otherwise the Contact and its first note are created, and a Suggested
        match is recorded for each Contact the details point to. See `contact_matching` for
        the rules.
        """
        self.require(CONTACT_READ)
        contact = self._valid_new_contact(fields)
        with audited_transaction(self._audit_actor):
            contact_matching.lock_matching()
            reasons = contact_matching.candidates(fields).reasons()
            all_checked = reasons.keys() <= set(checked_ids)
            if all_checked:
                contact.save()
                # If `add_note` refuses the note, the transaction rolls back the Contact too.
                if first_note:
                    self.add_note(contact.id, first_note, sensitive=note_sensitive)
                contact_matching.suggest(contact.id, reasons)
        # The notice only shows the matches, so it is built after the lock is released.
        if not all_checked:
            return NewContactCheck(None, self._possible_matches(reasons))
        return NewContactCheck(self._record(contact), ())

    def _possible_matches(self, reasons: Mapping[int, str]) -> tuple[PossibleMatch, ...]:
        """Return each Contact with its reason, oldest first, as the reader may see them."""
        hidden = self._hidden_fields()
        contacts = Contact.objects.filter(pk__in=reasons).order_by("pk")
        return tuple(
            PossibleMatch(
                contact_summary(contact, MATCH_FIELDS, hidden),
                contact_matching.reason_label(reasons[contact.pk], hidden),
            )
            for contact in contacts
        )

    def suggested_matches(
        self, *, contact_ids: Collection[int] | None = None
    ) -> list[SuggestedMatchRecord]:
        """Return the Suggested matches waiting for staff, oldest first.

        Given `contact_ids`, return only the matches whose newer Contact is one of them.
        """
        self.require(CONTACT_READ)
        hidden = self._hidden_fields()
        matches = SuggestedMatch.objects.filter(status=SuggestedMatch.Status.PENDING)
        if contact_ids is not None:
            matches = matches.filter(contact_id__in=contact_ids)
        matches = matches.select_related("contact", "matched_contact").order_by(
            "suggested_at", "id"
        )
        return [
            SuggestedMatchRecord(
                match.id,
                contact_summary(match.contact, MATCH_FIELDS, hidden),
                contact_summary(match.matched_contact, MATCH_FIELDS, hidden),
                contact_matching.reason_label(match.reason, hidden),
            )
            for match in matches
        ]

    def resolve_suggested_match(self, match_id: int, *, confirm: bool) -> None:
        """Confirm a Suggested match, which merges the new Contact into the existing one, or
        reject it, which keeps both and stops the pair being suggested again.

        A match that is no longer waiting raises `NotFoundError`.
        """
        self.require(CONTACT_WRITE)
        pending = SuggestedMatch.objects.filter(status=SuggestedMatch.Status.PENDING)
        with audited_transaction(self._audit_actor):
            # Every merge takes the matching lock first, so while this transaction holds it,
            # no merge can move or delete the match.
            contact_matching.lock_matching()
            match = find_record(pending.select_for_update(), match_id, NotFoundError)
            if confirm:
                self.merge_contacts(match.matched_contact_id, match.contact_id)
                return
            match.status = SuggestedMatch.Status.REJECTED
            match.save(update_fields=["status"])
