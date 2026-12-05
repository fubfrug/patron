"""The links in the header of every signed-in page: one for each page the user may open."""

from __future__ import annotations

from dataclasses import dataclass

from django.http import HttpRequest
from django.urls import reverse

from patron.core.crm import Crm
from patron.core.permissions import ACCESS_MANAGE, CONTACT_READ, CONTACT_WRITE, PLUGIN_MANAGE


@dataclass(frozen=True)
class NavigationLink:
    label: str
    url: str
    is_current: bool


# Each page as (label, URL name, the Permission it needs), in header order.
CONTACT_PAGES = (
    ("Find a Contact", "search", CONTACT_READ),
    ("Add a Contact", "new_contact", CONTACT_WRITE),
    ("Suggested matches", "suggested_matches", CONTACT_READ),
)
# The import page has no single Permission: it opens for anyone who may import any target.
IMPORT_PAGE = ("Import a CSV file", "csv_import")
SETUP_PAGES = (
    ("Contact fields", "contact_fields", ACCESS_MANAGE),
    ("Roles", "roles", ACCESS_MANAGE),
    ("Groups", "groups", ACCESS_MANAGE),
    ("Invitations", "invitations", ACCESS_MANAGE),
    ("Plugins", "plugins", PLUGIN_MANAGE),
)


def navigation(request: HttpRequest) -> dict[str, list[NavigationLink]]:
    """Template context processor: `navigation_links` for a signed-in user, else nothing."""
    if not request.user.is_authenticated:
        return {}
    return {"navigation_links": _links_for(request)}


def _links_for(request: HttpRequest) -> list[NavigationLink]:
    crm = Crm(request.user)
    held = crm.permissions()
    pages = [(label, name) for label, name, needed in CONTACT_PAGES if needed in held]
    if crm.import_targets():
        pages.append(IMPORT_PAGE)
    pages += [(label, name) for label, name, needed in SETUP_PAGES if needed in held]
    return [_link(request, label, name) for label, name in pages]


def _link(request: HttpRequest, label: str, url_name: str) -> NavigationLink:
    url = reverse(url_name)
    return NavigationLink(label=label, url=url, is_current=request.path == url)
