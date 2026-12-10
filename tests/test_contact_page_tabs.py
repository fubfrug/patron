"""Smoke tests: the Contact page opens on an Overview, has a tab per area, keeps the inspector in
the Admin's layout order on every tab, and shows the list pane beside the record.
"""

from __future__ import annotations

import re

import pytest
from django.test import Client

from patron.core.contact_record import ContactRecord
from patron.core.crm import Crm

TABS = {"Overview": "", "Notes": "notes/", "Relationships": "relationships/"}


@pytest.fixture
def maria(crm: Crm) -> ContactRecord:
    return crm.create_contact(
        {"kind": "person", "name": "Maria Ortega", "form_of_address": "Judge Ortega"}
    )


def tab_bar(page: str) -> str:
    [tabs] = re.findall(r'<nav class="tabs" aria-label="[^"]+">.*?</nav>', page, re.DOTALL)
    return tabs


def inspector(page: str) -> str:
    [aside] = re.findall(r'<aside class="inspector".*?</aside>', page, re.DOTALL)
    return aside


def list_pane(page: str) -> str:
    [pane] = re.findall(r'<section class="list-pane[^"]*".*?</section>', page, re.DOTALL)
    return pane


@pytest.mark.parametrize("tab", sorted(TABS))
def test_the_current_tab_is_marked(staff_client: Client, maria: ContactRecord, tab: str) -> None:
    page = staff_client.get(f"/contacts/{maria.id}/{TABS[tab]}").text

    current = re.findall(r'<a href="([^"]+)" aria-current="page">([^<]+)', tab_bar(page))
    assert [(href, label.strip()) for href, label in current] == [
        (f"/contacts/{maria.id}/{TABS[tab]}", tab)
    ]
    assert tab_bar(page).count("<a ") == len(TABS)


def test_a_tab_shows_its_count(staff_client: Client, crm: Crm, maria: ContactRecord) -> None:
    for text in ("First", "Second"):
        crm.add_note(maria.id, text)

    tabs = tab_bar(staff_client.get(f"/contacts/{maria.id}/").text)

    assert re.search(r"Notes\s*<span[^>]*>2</span>", tabs)


def test_the_overview_shows_the_newest_notes_and_links_to_all(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    for number in range(1, 6):
        crm.add_note(maria.id, f"Note number {number}")

    page = staff_client.get(f"/contacts/{maria.id}/").text
    overview = page.split('<nav class="tabs"')[1]

    assert "Note number 5" in overview
    assert "Note number 3" in overview
    assert "Note number 1" not in overview
    assert f'<a href="/contacts/{maria.id}/notes/">All 5 notes</a>' in overview


def test_the_overview_shows_relationships_and_links_to_all(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})
    crm.add_relationship(maria.id, "employer", council.id)

    overview = staff_client.get(f"/contacts/{maria.id}/").text.split('<nav class="tabs"')[1]

    assert "Tarrant Labor Council" in overview
    assert f'<a href="/contacts/{maria.id}/relationships/">All 1 Relationship</a>' in overview


def test_the_notes_tab_lists_every_note_and_the_add_form(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    for number in range(1, 6):
        crm.add_note(maria.id, f"Note number {number}")

    page = staff_client.get(f"/contacts/{maria.id}/notes/").text

    assert all(f"Note number {number}" in page for number in range(1, 6))
    assert f'action="/contacts/{maria.id}/notes/"' in page


def test_the_relationships_tab_offers_add_and_remove(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})
    crm.add_relationship(maria.id, "employer", council.id)
    [link] = crm.contact_relationships(maria.id)

    page = staff_client.get(f"/contacts/{maria.id}/relationships/").text

    assert f'action="/contacts/{maria.id}/relationships/{link.relationship_id}/remove/"' in page
    assert f'href="/contacts/{maria.id}/relationships/new/"' in page


@pytest.mark.parametrize("tab", sorted(TABS))
def test_the_inspector_follows_the_admins_layout_order_on_every_tab(
    staff_client: Client, admin_crm: Crm, maria: ContactRecord, tab: str
) -> None:
    admin_crm.set_contact_layout(
        "person",
        [
            ("Tags first", ("tags",)),
            ("How to address her", ("form_of_address",)),
            ("Who she knows", ("relationships",)),
        ],
    )

    aside = inspector(staff_client.get(f"/contacts/{maria.id}/{TABS[tab]}").text)

    headings = re.findall(r"<h2[^>]*>([^<]+)</h2>", aside)
    assert headings == ["Tags first", "How to address her", "Who she knows"]
    assert "Judge Ortega" in aside


def test_tags_are_comma_separated_links(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    crm.add_tag(maria.id, "Volunteer")
    crm.add_tag(maria.id, "Block walker")

    page = staff_client.get(f"/contacts/{maria.id}/").text

    assert (
        '<a href="/contacts/?q=Block%20walker">Block walker</a>, '
        '<a href="/contacts/?q=Volunteer">Volunteer</a>'
    ) in inspector(page)
    assert "chip" not in page


def test_the_contact_page_shows_the_list_pane_with_the_open_contact_selected(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    other = crm.create_contact({"kind": "person", "name": "Maria Lopez"})

    page = staff_client.get(f"/contacts/{maria.id}/", {"q": "Maria"}).text
    pane = list_pane(page)

    assert 'type="search" name="q" value="Maria"' in pane
    assert f'<a href="/contacts/{other.id}/?q=Maria">' in pane
    assert f'<a href="/contacts/{maria.id}/?q=Maria" aria-current="page">' in pane
    assert pane.count('aria-current="page"') == 1


def test_the_tabs_and_back_link_keep_the_search(staff_client: Client, maria: ContactRecord) -> None:
    page = staff_client.get(f"/contacts/{maria.id}/", {"q": "Maria"}).text

    assert f'href="/contacts/{maria.id}/notes/?q=Maria"' in tab_bar(page)
    assert '<a class="back-to-results" href="/contacts/?q=Maria">Back to results</a>' in page


def test_with_no_search_the_list_pane_shows_the_open_contact(
    staff_client: Client, maria: ContactRecord
) -> None:
    pane = list_pane(staff_client.get(f"/contacts/{maria.id}/").text)

    assert f'<a href="/contacts/{maria.id}/" aria-current="page">' in pane


def test_the_find_a_contact_page_shows_the_list_pane(
    staff_client: Client, maria: ContactRecord
) -> None:
    pane = list_pane(staff_client.get("/contacts/", {"q": "Ortega"}).text)

    assert f'<a href="/contacts/{maria.id}/?q=Ortega">' in pane
    assert "Judge Ortega" in pane
    assert 'aria-current="page"' not in pane


def test_no_initials_avatar_or_note_card_remains(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    crm.add_note(maria.id, "Loves talking about manatees")

    page = staff_client.get(f"/contacts/{maria.id}/").text

    assert "avatar" not in page
    assert 'class="note"' not in page


@pytest.mark.parametrize("tab", sorted(TABS))
def test_a_tab_of_a_merged_contact_shows_the_kept_contacts_records(
    staff_client: Client, crm: Crm, maria: ContactRecord, tab: str
) -> None:
    duplicate = crm.create_contact({"kind": "person", "name": "Maria Ortega"})
    council = crm.create_contact({"kind": "organization", "name": "Tarrant Labor Council"})
    crm.add_relationship(maria.id, "employer", council.id)
    crm.add_tag(maria.id, "Volunteer")
    crm.merge_contacts(maria.id, duplicate.id)

    page = staff_client.get(f"/contacts/{duplicate.id}/{TABS[tab]}", follow=True).text

    assert "Tarrant Labor Council" in inspector(page)
    assert ">Volunteer</a>" in inspector(page)


def test_adding_a_note_keeps_the_search(staff_client: Client, maria: ContactRecord) -> None:
    form = staff_client.get(f"/contacts/{maria.id}/notes/", {"q": "Maria"}).text
    added = staff_client.post(
        f"/contacts/{maria.id}/notes/?q=Maria", {"text": "Called back"}, follow=True
    )

    assert f'action="/contacts/{maria.id}/notes/?q=Maria"' in form
    assert added.redirect_chain == [(f"/contacts/{maria.id}/notes/?q=Maria", 302)]


def test_the_overview_shows_the_newest_relationships(
    staff_client: Client, crm: Crm, maria: ContactRecord
) -> None:
    for name in ["Alpha Co", "Bravo Co", "Charlie Co", "Delta Co", "Echo Co", "Zulu Co"]:
        employer = crm.create_contact({"kind": "organization", "name": name})
        crm.add_relationship(maria.id, "employer", employer.id)

    overview = staff_client.get(f"/contacts/{maria.id}/").text.split('<nav class="tabs"')[1]

    assert "Zulu Co" in overview
    assert "Alpha Co" not in overview
