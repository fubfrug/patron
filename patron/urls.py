"""URL routes for Patron."""

from __future__ import annotations

from django.contrib.auth.views import LoginView
from django.urls import path

from patron.core.access_pages import (
    clone_role_page,
    dismiss_notice_page,
    group_page,
    groups_page,
    new_group_page,
    new_role_page,
    role_page,
    roles_page,
)
from patron.core.contact_pages import contact_page, edit_contact_page, new_contact_page
from patron.core.plugin_pages import (
    disable_plugin_page,
    enable_plugin_page,
    export_plugin_page,
    install_plugin_page,
    plugin_page,
    plugins_page,
    remove_plugin_page,
)
from patron.home_page import home_page

urlpatterns = [
    path("", home_page, name="home"),
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("contacts/new/", new_contact_page, name="new_contact"),
    path("contacts/<int:contact_id>/", contact_page, name="contact"),
    path("contacts/<int:contact_id>/edit/", edit_contact_page, name="edit_contact"),
    path("access/roles/", roles_page, name="roles"),
    path("access/roles/new/", new_role_page, name="new_role"),
    path("access/roles/<int:role_id>/", role_page, name="role"),
    path("access/roles/<int:role_id>/clone/", clone_role_page, name="clone_role"),
    path("access/groups/", groups_page, name="groups"),
    path("access/groups/new/", new_group_page, name="new_group"),
    path("access/groups/<int:group_id>/", group_page, name="group"),
    path("access/notices/<int:notice_id>/dismiss/", dismiss_notice_page, name="dismiss_notice"),
    path("plugins/", plugins_page, name="plugins"),
    path("plugins/<str:name>/", plugin_page, name="plugin"),
    path("plugins/<str:name>/install/", install_plugin_page, name="install_plugin"),
    path("plugins/<str:name>/disable/", disable_plugin_page, name="disable_plugin"),
    path("plugins/<str:name>/enable/", enable_plugin_page, name="enable_plugin"),
    path("plugins/<str:name>/export/", export_plugin_page, name="export_plugin"),
    path("plugins/<str:name>/remove/", remove_plugin_page, name="remove_plugin"),
]
