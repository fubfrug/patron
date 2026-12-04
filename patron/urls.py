"""URL routes for Patron."""

from __future__ import annotations

from django.contrib.auth.views import LogoutView
from django.urls import path

from patron.core.access_pages import (
    clone_role_page,
    group_page,
    groups_page,
    invitations_page,
    new_group_page,
    new_role_page,
    role_page,
    roles_page,
)
from patron.core.contact_pages import (
    add_note_page,
    contact_page,
    edit_contact_page,
    new_contact_page,
)
from patron.core.contact_setup_pages import (
    contact_fields_page,
    contact_layout_page,
    sensitive_fields_page,
)
from patron.core.invitation_pages import accept_invitation_page
from patron.core.two_step_pages import SignInView, sign_in_code_page, two_step_page
from patron.home_page import home_page

urlpatterns = [
    path("", home_page, name="home"),
    path("accounts/login/", SignInView.as_view(), name="login"),
    path("accounts/login/code/", sign_in_code_page, name="sign_in_code"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("accounts/two-step/", two_step_page, name="two_step"),
    path("accounts/invitation/<str:token>/", accept_invitation_page, name="accept_invitation"),
    path("contacts/new/", new_contact_page, name="new_contact"),
    path("contacts/<int:contact_id>/", contact_page, name="contact"),
    path("contacts/<int:contact_id>/edit/", edit_contact_page, name="edit_contact"),
    path("contacts/<int:contact_id>/notes/", add_note_page, name="add_note"),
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
    path("access/invitations/", invitations_page, name="invitations"),
]
