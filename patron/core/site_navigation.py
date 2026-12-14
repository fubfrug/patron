"""The main menu of every signed-in page: a link to each page the user may open, in groups.

A plugin adds its own pages, a Plugin contract extension, in `AppConfig.ready()`:

    register_menu_page("donations", MenuPage("Deposit batches", "donations:deposit_batches", ...))

Its pages follow the naming rules of every plugin offering, in `plugin_offerings`, and show
only while the plugin is enabled.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass

from django.http import HttpRequest
from django.urls import reverse

from patron.core.crm import Crm
from patron.core.import_targets import permitted_targets
from patron.core.permissions import (
    ACCESS_MANAGE,
    CONTACT_READ,
    CONTACT_WRITE,
    PLUGIN_MANAGE,
    permission_prefix,
)
from patron.core.plugin_offerings import PluginOfferings

# The core's groups. The menu shows the core's pages first, then each plugin's, then Admin pages.
CONTACTS_GROUP = "Contacts"
ADMIN_GROUP = "Admin"


@dataclass(frozen=True)
class Page:
    """One page in the main menu, and whether a user with these Permissions may open it.

    `icon` names a template in the `icon_folder` template folder, without its `.html`
    extension. A core page's icons live in `patron/templates/icons/`.
    """

    label: str
    url_name: str
    icon: str
    group: str
    opens: Callable[[Collection[str]], bool]
    icon_folder: str = "icons"


@dataclass(frozen=True)
class MenuPage:
    """One page a plugin adds to the main menu.

    Attributes:
        label: The link's text, such as "Deposit batches".
        url_name: The page's route name, in the plugin's URL namespace, such as
            `donations:deposit_batches`. It also names the page as a plugin offering.
        icon: The plugin's icon template in its `<plugin>/icons/` template folder, without
            its `.html` extension. The folder keeps it from replacing another's icon.
        group: The heading of the plugin's group in the menu, such as "Donations".
        permission: The Permission a user needs to see the link, one of the plugin's own.
    """

    label: str
    url_name: str
    icon: str
    group: str
    permission: str

    @property
    def name(self) -> str:
        return self.url_name

    @property
    def plugin(self) -> str:
        return permission_prefix(self.permission)

    def as_page(self) -> Page:
        return Page(
            self.label,
            self.url_name,
            self.icon,
            self.group,
            _holds(self.permission),
            icon_folder=f"{self.plugin}/icons",
        )


_plugin_pages = PluginOfferings[MenuPage]("menu page")


def register_menu_page(plugin: str, page: MenuPage) -> None:
    """Show the page in the main menu while the plugin is installed and enabled.

    Raises:
        ValueError: the page's route name is not in the plugin's URL namespace, or its
            Permission is not one of the plugin's own.
    """
    if page.plugin != plugin:
        raise ValueError(
            f"A {plugin} menu page needs a {plugin}: Permission, not {page.permission}."
        )
    _plugin_pages.register(plugin, page)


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


# Each core page in the order the menu shows it within its group.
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
    pages = [*PAGES, *(page.as_page() for page in _plugin_pages.offered())]
    groups = []
    for title in _group_order(pages):
        shown = [page for page in pages if page.group == title and page.opens(held)]
        if shown:
            groups.append(NavigationGroup(title, tuple(_link(request, page) for page in shown)))
    return {"navigation_groups": groups}


def _group_order(pages: list[Page]) -> list[str]:
    """Contacts first and Admin last, with each plugin's group between, in the order found."""
    plugin_groups = dict.fromkeys(
        page.group for page in pages if page.group not in (CONTACTS_GROUP, ADMIN_GROUP)
    )
    return [CONTACTS_GROUP, *plugin_groups, ADMIN_GROUP]


def _link(request: HttpRequest, page: Page) -> NavigationLink:
    url = reverse(page.url_name)
    return NavigationLink(
        label=page.label,
        url=url,
        icon_template=f"{page.icon_folder}/{page.icon}.html",
        is_current=request.path == url,
    )
