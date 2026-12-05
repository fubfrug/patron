"""Seam 1: staff confirm or reject Suggested matches through `Crm.resolve_suggested_match`."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User

from patron.core.contact_matching import MatchOutcome
from patron.core.crm import Crm
from patron.core.permissions import CONTACT_READ, PermissionDeniedError
from patron.core.record_lookup import NotFoundError

MARIA = {"kind": "person", "name": "Maria Ortega", "postal_code": "76104"}


def suggested_pairs(crm: Crm) -> list[tuple[int, int]]:
    return [(match.contact.id, match.matched_contact.id) for match in crm.suggested_matches()]


def test_rejecting_a_suggested_match_keeps_both_contacts_and_clears_it(crm: Crm) -> None:
    maria = crm.create_contact(MARIA)
    newcomer = crm.find_or_suggest(MARIA).contact
    [match] = crm.suggested_matches()

    crm.resolve_suggested_match(match.id, confirm=False)

    assert suggested_pairs(crm) == []
    assert crm.get_contact(maria.id).id == maria.id
    assert crm.get_contact(newcomer.id).id == newcomer.id


def test_confirming_a_suggested_match_merges_the_new_contact_into_the_existing_one(
    crm: Crm,
) -> None:
    maria = crm.create_contact(MARIA)
    newcomer = crm.find_or_suggest(MARIA).contact
    crm.add_note(newcomer.id, "Gave at the spring gala.")
    [match] = crm.suggested_matches()

    crm.resolve_suggested_match(match.id, confirm=True)

    assert suggested_pairs(crm) == []
    assert crm.get_contact(newcomer.id).id == maria.id
    assert [note.text for note in crm.get_contact(maria.id).notes] == ["Gave at the spring gala."]


def test_a_resolved_match_cannot_be_resolved_again(crm: Crm) -> None:
    crm.create_contact(MARIA)
    crm.find_or_suggest(MARIA)
    [match] = crm.suggested_matches()
    crm.resolve_suggested_match(match.id, confirm=False)

    with pytest.raises(NotFoundError):
        crm.resolve_suggested_match(match.id, confirm=True)


def test_a_rejected_pair_is_not_suggested_again_after_a_merge(crm: Crm) -> None:
    maria = crm.create_contact(MARIA)
    second = crm.find_or_suggest(MARIA).contact
    [rejected] = crm.suggested_matches()
    crm.resolve_suggested_match(rejected.id, confirm=False)
    third = crm.find_or_suggest(MARIA)
    assert third.outcome == MatchOutcome.SUGGESTED
    assert sorted(suggested_pairs(crm)) == [
        (third.contact.id, maria.id),
        (third.contact.id, second.id),
    ]

    # Staff say the third is the second: the third's suggestion with Maria now names the
    # second, a pair staff rejected.
    [with_second] = [
        match for match in crm.suggested_matches() if match.matched_contact.id == second.id
    ]
    crm.resolve_suggested_match(with_second.id, confirm=True)

    assert suggested_pairs(crm) == []


def test_a_rejection_carries_over_to_the_same_pair_the_kept_contact_had_waiting(
    crm: Crm,
) -> None:
    maria = crm.create_contact(MARIA)
    second = crm.find_or_suggest(MARIA).contact
    third = crm.find_or_suggest(MARIA).contact
    by_pair = {
        (match.contact.id, match.matched_contact.id): match.id for match in crm.suggested_matches()
    }
    crm.resolve_suggested_match(by_pair[(third.id, maria.id)], confirm=False)

    crm.resolve_suggested_match(by_pair[(third.id, second.id)], confirm=True)

    assert suggested_pairs(crm) == []


def test_a_waiting_match_follows_its_contact_through_a_merge(crm: Crm) -> None:
    maria = crm.create_contact(MARIA)
    newcomer = crm.find_or_suggest(MARIA).contact
    kept = crm.create_contact({"kind": "person", "name": "M. Ortega"})

    crm.merge_contacts(kept.id, newcomer.id)

    assert suggested_pairs(crm) == [(kept.id, maria.id)]


def test_matching_and_resolving_need_contact_write(admin_crm: Crm, crm: Crm) -> None:
    reader = User.objects.create_user(username="reader")
    role = admin_crm.create_role("Reader", [CONTACT_READ])
    admin_crm.create_group("Readers", role_ids=[role.id], member_ids=[reader.id])
    crm.create_contact(MARIA)
    crm.find_or_suggest(MARIA)
    [match] = crm.suggested_matches()

    with pytest.raises(PermissionDeniedError):
        Crm(reader).find_or_suggest(MARIA)
    with pytest.raises(PermissionDeniedError):
        Crm(reader).resolve_suggested_match(match.id, confirm=True)

    assert [waiting.id for waiting in crm.suggested_matches()] == [match.id]


def test_a_reader_who_may_not_see_the_phone_is_not_told_the_phones_match(
    admin_crm: Crm, crm: Crm, volunteer_user: User
) -> None:
    crm.create_contact({"kind": "person", "name": "Maria Ortega", "phone": "817-555-0100"})
    crm.find_or_suggest({"kind": "person", "name": "Luis Ortega", "phone": "817-555-0100"})
    admin_crm.set_field_sensitive("phone", sensitive=True)

    [match] = Crm(volunteer_user).suggested_matches()

    assert match.reason == "Possible match"
    assert "phone" not in match.contact.fields
