"""Smoke tests: staff confirm or reject Suggested matches on a page."""

from __future__ import annotations

import pytest
from django.test import Client

from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm
from patron.core.plugin_handlers import register_merge_handler

MARIA = {"kind": "person", "name": "Maria Ortega", "postal_code": "76104"}


def suggest_maria_twice(crm: Crm) -> tuple[ContactRecord, ContactRecord, int]:
    maria = crm.create_contact({**MARIA, "email": "maria@example.org"})
    newcomer = crm.find_or_suggest({**MARIA, "phone": "817-555-0100"}).contact
    [match] = crm.suggested_matches()
    return maria, newcomer, match.id


def test_staff_see_each_suggested_match_with_both_contacts_and_the_reason(
    staff_client: Client, crm: Crm
) -> None:
    maria, newcomer, _ = suggest_maria_twice(crm)
    home = staff_client.get("/").text

    page = staff_client.get("/contacts/suggested-matches/").text

    assert 'href="/contacts/suggested-matches/"' in home
    assert "Same name and ZIP" in page
    assert "maria@example.org" in page
    assert "817-555-0100" in page
    assert f'href="/contacts/{maria.id}/"' in page
    assert f'href="/contacts/{newcomer.id}/"' in page


def test_confirming_on_the_page_merges_the_pair(staff_client: Client, crm: Crm) -> None:
    maria, newcomer, match_id = suggest_maria_twice(crm)

    response = staff_client.post(
        f"/contacts/suggested-matches/{match_id}/", {"decision": "confirm"}, follow=True
    )

    assert response.redirect_chain == [("/contacts/suggested-matches/", 302)]
    assert "No Suggested matches are waiting" in response.text
    assert crm.get_contact(newcomer.id).id == maria.id


def test_rejecting_on_the_page_keeps_both_contacts(staff_client: Client, crm: Crm) -> None:
    maria, newcomer, match_id = suggest_maria_twice(crm)

    staff_client.post(f"/contacts/suggested-matches/{match_id}/", {"decision": "reject"})

    assert crm.suggested_matches() == []
    assert crm.get_contact(newcomer.id).id == newcomer.id
    assert crm.get_contact(maria.id).id == maria.id


def test_a_decision_the_page_does_not_offer_changes_nothing(staff_client: Client, crm: Crm) -> None:
    _, _, match_id = suggest_maria_twice(crm)

    response = staff_client.post(
        f"/contacts/suggested-matches/{match_id}/", {"decision": "merge everything"}
    )

    assert response.status_code == 400
    assert [match.id for match in crm.suggested_matches()] == [match_id]


@pytest.mark.usefixtures("no_plugin_handlers")
def test_a_confirm_a_plugin_refuses_says_so_and_changes_nothing(
    staff_client: Client, admin_crm: Crm, crm: Crm
) -> None:
    _, newcomer, match_id = suggest_maria_twice(crm)
    admin_crm.install_plugin("widgets", accept_full_access=True)

    def refuse(kept_id: int, absorbed_id: int) -> None:
        raise RuntimeError("widgets could not move its records")

    register_merge_handler("widgets", refuse)

    response = staff_client.post(
        f"/contacts/suggested-matches/{match_id}/", {"decision": "confirm"}
    )

    assert response.status_code == 409
    assert "Merge failed" in response.text
    assert crm.get_contact(newcomer.id).id == newcomer.id
    assert [match.id for match in crm.suggested_matches()] == [match_id]


def test_the_suggested_matches_page_requires_sign_in(client: Client, db: None) -> None:
    response = client.get("/contacts/suggested-matches/")

    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")
