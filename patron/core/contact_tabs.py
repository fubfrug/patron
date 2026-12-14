"""The tabs of the Contact page: the Overview first, then one tab per area, such as Notes.

Tabs are links. Each tab's link keeps the search the user came from, so the list pane beside
the record stays the same from tab to tab.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from django.urls import reverse


@dataclass(frozen=True)
class ContactTab:
    """One tab: its label, its page's URL name, and the template that draws its body."""

    label: str
    url_name: str
    template: str


OVERVIEW = ContactTab("Overview", "contact", "core/overview_tab.html")
NOTES = ContactTab("Notes", "contact_notes", "core/notes_tab.html")
RELATIONSHIPS = ContactTab("Relationships", "contact_relationships", "core/relationships_tab.html")
CONTACT_TABS = (OVERVIEW, NOTES, RELATIONSHIPS)


@dataclass(frozen=True)
class ShownTab:
    label: str
    url: str
    count: int | None
    is_current: bool


def shown_tabs(
    contact_id: int, current: ContactTab, counts: Mapping[ContactTab, int], query_suffix: str
) -> tuple[ShownTab, ...]:
    """Return each tab as the page links it. A tab with a count shows it, as in `Notes 8`."""
    return tuple(
        ShownTab(
            label=tab.label,
            url=reverse(tab.url_name, args=[contact_id]) + query_suffix,
            count=counts.get(tab),
            is_current=tab == current,
        )
        for tab in CONTACT_TABS
    )


def new_contact_tabs(url: str) -> tuple[ShownTab, ...]:
    """Return the tabs of a new Contact: only the Overview. The others open after the first save."""
    return (ShownTab(OVERVIEW.label, url, count=None, is_current=True),)
