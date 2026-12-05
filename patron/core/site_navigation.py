"""The links in the header of every signed-in page: one for each page the user may open."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass

from django.http import HttpRequest
from django.urls import reverse

from patron.core.crm import Crm
from patron.core.import_targets import permitted_targets
from patron.core.permissions import ACCESS_MANAGE, CONTACT_READ, CONTACT_WRITE, PLUGIN_MANAGE


@dataclass(frozen=True)
class NavigationLink:
    label: str
    url: str
    is_current: bool


def _holds(permission: str) -> Callable[[Collection[str]], bool]:
    return lambda held: permission in held


def _may_import(held: Collection[str]) -> bool:
    """The import page opens for anyone who may import any target, so it has no one Permission."""
    return bool(permitted_targets(held))


# Each page as (label, URL name, whether a user with these Permissions may open it), in order.
PAGES = (
    ("Find a Contact", "search", _holds(CONTACT_READ)),
    ("Add a Contact", "new_contact", _holds(CONTACT_WRITE)),
    ("Suggested matches", "suggested_matches", _holds(CONTACT_READ)),
    ("Import a CSV file", "csv_import", _may_import),
    ("Contact fields", "contact_fields", _holds(ACCESS_MANAGE)),
    ("Roles", "roles", _holds(ACCESS_MANAGE)),
    ("Groups", "groups", _holds(ACCESS_MANAGE)),
    ("Invitations", "invitations", _holds(ACCESS_MANAGE)),
    ("Plugins", "plugins", _holds(PLUGIN_MANAGE)),
)


def navigation(request: HttpRequest) -> dict[str, list[NavigationLink]]:
    """Template context processor: `navigation_links` for a signed-in user, else nothing."""
    if not request.user.is_authenticated:
        return {}
    held = Crm(request.user).permissions()
    links = [_link(request, label, name) for label, name, opens in PAGES if opens(held)]
    return {"navigation_links": links}


def _link(request: HttpRequest, label: str, url_name: str) -> NavigationLink:
    url = reverse(url_name)
    return NavigationLink(label=label, url=url, is_current=request.path == url)
