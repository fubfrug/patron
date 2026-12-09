"""The main menu of every signed-in page: a link to each page the user may open, in groups."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass

from django.http import HttpRequest
from django.urls import reverse

from patron.core.crm import Crm
from patron.core.import_targets import permitted_targets
from patron.core.permissions import ACCESS_MANAGE, CONTACT_READ, CONTACT_WRITE, PLUGIN_MANAGE

# The menu's groups, in the order it shows them: the core's pages first, then Admin pages.
CONTACTS_GROUP = "Contacts"
ADMIN_GROUP = "Admin"
GROUP_ORDER = (CONTACTS_GROUP, ADMIN_GROUP)


@dataclass(frozen=True)
class Page:
    """One page in the main menu, and whether a user with these Permissions may open it.

    `icon` names a template in `patron/templates/icons/`, without its `.html` extension.
    """

    label: str
    url_name: str
    icon: str
    group: str
    opens: Callable[[Collection[str]], bool]


@dataclass(frozen=True)
class NavigationLink:
    label: str
    url: str
    icon_template: str
    is_current: bool


@dataclass(frozen=True)
class NavigationGroup:
    title: str
    links: tuple[NavigationLink, ...]


def _holds(permission: str) -> Callable[[Collection[str]], bool]:
    return lambda held: permission in held


def _may_import(held: Collection[str]) -> bool:
    """The import page opens for anyone who may import any target, so it has no one Permission."""
    return bool(permitted_targets(held))


# Each page in the order the menu shows it within its group.
PAGES = (
    Page("Find a Contact", "search", "search", CONTACTS_GROUP, _holds(CONTACT_READ)),
    Page("Add a Contact", "new_contact", "user-plus", CONTACTS_GROUP, _holds(CONTACT_WRITE)),
    Page(
        "Suggested matches", "suggested_matches", "git-merge", CONTACTS_GROUP, _holds(CONTACT_READ)
    ),
    Page("Import a CSV file", "csv_import", "file-up", CONTACTS_GROUP, _may_import),
    Page(
        "Contact fields", "contact_fields", "text-cursor-input", ADMIN_GROUP, _holds(ACCESS_MANAGE)
    ),
    Page("Roles", "roles", "shield", ADMIN_GROUP, _holds(ACCESS_MANAGE)),
    Page("Groups", "groups", "users", ADMIN_GROUP, _holds(ACCESS_MANAGE)),
    Page("Invitations", "invitations", "mail", ADMIN_GROUP, _holds(ACCESS_MANAGE)),
    Page("Plugins", "plugins", "puzzle", ADMIN_GROUP, _holds(PLUGIN_MANAGE)),
)


def navigation(request: HttpRequest) -> dict[str, list[NavigationGroup]]:
    """Template context processor: `navigation_groups` for a signed-in user, else nothing.

    A group with no page the user may open is left out.
    """
    if not request.user.is_authenticated:
        return {}
    held = Crm(request.user).permissions()
    groups = []
    for title in GROUP_ORDER:
        pages = [page for page in PAGES if page.group == title and page.opens(held)]
        if pages:
            groups.append(NavigationGroup(title, tuple(_link(request, page) for page in pages)))
    return {"navigation_groups": groups}


def _link(request: HttpRequest, page: Page) -> NavigationLink:
    url = reverse(page.url_name)
    return NavigationLink(
        label=page.label,
        url=url,
        icon_template=f"icons/{page.icon}.html",
        is_current=request.path == url,
    )
