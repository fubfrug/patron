"""URL routes for Patron, then each loaded Feature plugin's own routes under its name."""

from __future__ import annotations

from importlib.util import find_spec

from django.apps import apps
from django.conf import settings
from django.contrib.auth.views import LogoutView
from django.urls import URLResolver, include, path

from patron.core.access_pages import (
    clone_role_page,
    dismiss_notice_page,
    group_page,
    groups_page,
    invitations_page,
    new_group_page,
    new_role_page,
    role_page,
    roles_page,
)
from patron.core.contact_pages import (
    add_tag_page,
    contact_notes_page,
    contact_page,
    contact_relationships_page,
    edit_contact_page,
    new_contact_page,
    remove_tag_page,
    search_page,
)
from patron.core.contact_setup_pages import (
    contact_fields_page,
    contact_layout_page,
    sensitive_fields_page,
)
from patron.core.csv_import_pages import confirm_page as csv_import_confirm_page
from patron.core.csv_import_pages import dry_run_page as csv_import_dry_run_page
from patron.core.csv_import_pages import upload_page as csv_import_upload_page
from patron.core.erase_pages import erase_contact_page
from patron.core.invitation_pages import accept_invitation_page
from patron.core.ldap_pages import sign_in_page as ldap_sign_in_page
from patron.core.merge_pages import merge_contacts_page
from patron.core.oidc_pages import callback_page as oidc_callback_page
from patron.core.oidc_pages import start_page as oidc_start_page
from patron.core.plugin_pages import (
    disable_plugin_page,
    enable_plugin_page,
    export_plugin_page,
    install_plugin_page,
    plugin_page,
    plugins_page,
    remove_plugin_page,
)
from patron.core.relationship_pages import new_relationship_page, remove_relationship_page
from patron.core.suggested_match_pages import (
    resolve_suggested_match_page,
    suggested_matches_page,
)
from patron.core.two_step_pages import SignInView, sign_in_code_page, two_step_page
from patron.home_page import home_page

urlpatterns = [
    path("", home_page, name="home"),
    path("accounts/login/", SignInView.as_view(), name="login"),
    path("accounts/login/code/", sign_in_code_page, name="sign_in_code"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("accounts/ldap/", ldap_sign_in_page, name="ldap_sign_in"),
    path("accounts/oidc/start/", oidc_start_page, name="oidc_start"),
    path("accounts/oidc/callback/", oidc_callback_page, name="oidc_callback"),
    path("accounts/two-step/", two_step_page, name="two_step"),
    path("accounts/invitation/<str:token>/", accept_invitation_page, name="accept_invitation"),
    path("contacts/", search_page, name="search"),
    path("contacts/new/", new_contact_page, name="new_contact"),
    path("contacts/import/", csv_import_upload_page, name="csv_import"),
    path("contacts/import/dry-run/", csv_import_dry_run_page, name="csv_import_dry_run"),
    path("contacts/import/confirm/", csv_import_confirm_page, name="csv_import_confirm"),
    path("contacts/suggested-matches/", suggested_matches_page, name="suggested_matches"),
    path(
        "contacts/suggested-matches/<int:match_id>/",
        resolve_suggested_match_page,
        name="resolve_suggested_match",
    ),
    path("contacts/<int:contact_id>/", contact_page, name="contact"),
    path("contacts/<int:contact_id>/edit/", edit_contact_page, name="edit_contact"),
    path("contacts/<int:contact_id>/tags/add/", add_tag_page, name="add_tag"),
    path("contacts/<int:contact_id>/tags/remove/", remove_tag_page, name="remove_tag"),
    path(
        "contacts/<int:contact_id>/relationships/new/",
        new_relationship_page,
        name="new_relationship",
    ),
    path(
        "contacts/<int:contact_id>/relationships/<int:relationship_id>/remove/",
        remove_relationship_page,
        name="remove_relationship",
    ),
    path("contacts/<int:contact_id>/notes/", contact_notes_page, name="contact_notes"),
    path(
        "contacts/<int:contact_id>/relationships/",
        contact_relationships_page,
        name="contact_relationships",
    ),
    path("contacts/<int:contact_id>/merge/", merge_contacts_page, name="merge_contacts"),
    path("contacts/<int:contact_id>/erase/", erase_contact_page, name="erase_contact"),
    path("access/roles/", roles_page, name="roles"),
    path("access/roles/new/", new_role_page, name="new_role"),
    path("access/roles/<int:role_id>/", role_page, name="role"),
    path("access/roles/<int:role_id>/clone/", clone_role_page, name="clone_role"),
    path("access/groups/", groups_page, name="groups"),
    path("access/groups/new/", new_group_page, name="new_group"),
    path("access/groups/<int:group_id>/", group_page, name="group"),
    path("setup/fields/", contact_fields_page, name="contact_fields"),
    path("setup/fields/sensitive/", sensitive_fields_page, name="sensitive_fields"),
    path("setup/layout/<str:kind>/", contact_layout_page, name="contact_layout"),
    path("access/notices/<int:notice_id>/dismiss/", dismiss_notice_page, name="dismiss_notice"),
    path("plugins/", plugins_page, name="plugins"),
    path("plugins/<str:name>/", plugin_page, name="plugin"),
    path("plugins/<str:name>/install/", install_plugin_page, name="install_plugin"),
    path("plugins/<str:name>/disable/", disable_plugin_page, name="disable_plugin"),
    path("plugins/<str:name>/enable/", enable_plugin_page, name="enable_plugin"),
    path("plugins/<str:name>/export/", export_plugin_page, name="export_plugin"),
    path("plugins/<str:name>/remove/", remove_plugin_page, name="remove_plugin"),
    path("access/invitations/", invitations_page, name="invitations"),
]


def _plugin_routes() -> list[URLResolver]:
    """Mount the `urls` module of each loaded Feature plugin that has one at `<name>/`.

    The path prefix and the URL namespace, both the plugin's name, keep a plugin's routes and
    route names from taking the core's or another plugin's. Reverse a plugin route by its
    namespace, such as `donations:record_donation`.
    """
    return [
        path(f"{plugin.name}/", include((f"{plugin.module}.urls", plugin.name)))
        for plugin in settings.PATRON_PLUGINS
        if plugin.is_feature
        and apps.is_installed(plugin.module)
        and find_spec(f"{plugin.module}.urls") is not None
    ]


urlpatterns += _plugin_routes()
