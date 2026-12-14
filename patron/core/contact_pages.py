"""Server-rendered pages where staff find, create, view, edit, and tag Contacts and add notes.

Every read and write goes through `Crm`, so each page shows only what the user may see and
offers only the fields the user may write.

The Contact page has a tab per area, and opens on the Overview. Every tab shows the list pane
of the search the user came from, and the inspector in the Admin's layout order.
"""

from __future__ import annotations

from urllib.parse import urlencode

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from patron.core.contact_fields import (
    CORE_CONTACT_FIELDS,
    CUSTOM_VALUE_MAX_LENGTH,
)
from patron.core.contact_layout import arrange, key_figure_row, offered_items
from patron.core.contact_merge import kept_contact_id
from patron.core.contact_record import ContactRecord
from patron.core.contact_search import SEARCH_RESULT_LIMIT
from patron.core.contact_tabs import NOTES, OVERVIEW, RELATIONSHIPS, ContactTab, shown_tabs
from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors
from patron.core.models import Contact, Tag
from patron.core.permissions import CONTACT_ERASE


def contact_form_class(crm: Crm) -> type[forms.ModelForm]:
    """Return a form for the Contact fields the actor may write. `Crm` does the write.

    The core fields come from the model. Each custom field is a text box after them.
    """
    writable = crm.writable_contact_fields()
    core_form = forms.modelform_factory(
        Contact, fields=[name for name in writable if name in CORE_CONTACT_FIELDS]
    )
    custom_boxes = {
        name: forms.CharField(label=item.label, max_length=CUSTOM_VALUE_MAX_LENGTH, required=False)
        for name, item in offered_items().items()
        if name in writable and name not in CORE_CONTACT_FIELDS
    }
    return type("ContactForm", (core_form,), custom_boxes)


# How many of the newest Relationships the Overview shows before its link to the tab.
OVERVIEW_RELATIONSHIP_COUNT = 5


class NoteForm(forms.Form):
    """The add-a-note form.

    The page shows the Sensitive box only to a user who may write Sensitive notes. The form
    still reads the box from every request, so `Crm` refuses a Sensitive note from anyone
    else instead of saving it as Standard.
    """

    text = forms.CharField(label="Note", widget=forms.Textarea(attrs={"rows": 3}))
    sensitive = forms.BooleanField(label="Sensitive", required=False)


class TagForm(forms.Form):
    name = forms.CharField(label="Tag", max_length=Tag._meta.get_field("name").max_length)


@login_required
def search_page(request: HttpRequest) -> HttpResponse:
    return render(request, "core/search.html", _list_pane(request, Crm(request.user)))


def _list_pane(
    request: HttpRequest, crm: Crm, open_contact: ContactRecord | None = None
) -> dict[str, object]:
    """Return the list pane's context: the search, its matches, and the search as a link suffix.

    With no search, the pane on a Contact page lists only the open Contact.
    """
    query = request.GET.get("q", "")
    contacts = [open_contact] if open_contact else []
    if query.strip():
        contacts = crm.search_contacts(query)
    return {
        "query": query,
        "query_suffix": _query_suffix(request),
        "pane_contacts": contacts,
        "more_not_shown": len(contacts) == SEARCH_RESULT_LIMIT,
    }


def _query_suffix(request: HttpRequest) -> str:
    """Return the search the user came from as `?q=...`, or nothing when there is none.

    Links and redirects between a Contact's tabs end with it, so the list pane stays the same.
    """
    query = request.GET.get("q", "")
    return f"?{urlencode({'q': query})}" if query.strip() else ""


@login_required
def new_contact_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    form = contact_form_class(crm)(request.POST or None)
    contact = save_or_add_errors(form, crm.create_contact)
    if contact is None:
        return render(request, "core/contact_form.html", {"form": form})
    return redirect("contact", contact_id=contact.id)


@login_required
def contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Show the Contact. The id of a Contact absorbed in a merge leads to the kept Contact."""
    kept_id = kept_contact_id(contact_id)
    if kept_id is not None:
        return redirect("contact", contact_id=kept_id)
    return _render_contact(request, Crm(request.user), contact_id, OVERVIEW)


@login_required
def contact_notes_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Show the Notes tab, or add the note the user sent and show the tab again."""
    crm = Crm(request.user)
    if request.method != "POST":
        return _render_contact(request, crm, contact_id, NOTES)
    form = NoteForm(request.POST)
    if not form.is_valid():
        return _render_contact(request, crm, contact_id, NOTES, note_form=form)
    crm.add_note(contact_id, form.cleaned_data["text"], sensitive=form.cleaned_data["sensitive"])
    return redirect(reverse("contact_notes", args=[contact_id]) + _query_suffix(request))


@login_required
def contact_relationships_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    return _render_contact(request, Crm(request.user), contact_id, RELATIONSHIPS)


@login_required
def edit_contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    form = contact_form_class(crm)(request.POST or None, initial=dict(contact.fields))
    saved = save_or_add_errors(
        form,
        lambda data: crm.update_contact(
            contact_id, {name: data[name] for name in form.changed_data}
        ),
    )
    if saved is None:
        return render(request, "core/contact_form.html", {"form": form, "contact": contact})
    return redirect("contact", contact_id=contact_id)


@require_POST
@login_required
def add_tag_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Tag the Contact. A refused tag shows the Contact page again with the reason."""
    crm = Crm(request.user)
    form = TagForm(request.POST)
    tag = save_or_add_errors(form, lambda data: crm.add_tag(contact_id, **data))
    if tag is None:
        return _render_contact(request, crm, contact_id, OVERVIEW, tag_form=form)
    return redirect("contact", contact_id=contact_id)


@require_POST
@login_required
def remove_tag_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    Crm(request.user).remove_tag(contact_id, request.POST.get("name", ""))
    return redirect("contact", contact_id=contact_id)


def _render_contact(
    request: HttpRequest,
    crm: Crm,
    contact_id: int,
    tab: ContactTab,
    *,
    note_form: NoteForm | None = None,
    tag_form: TagForm | None = None,
) -> HttpResponse:
    """Show one tab of a Contact, with the list pane and the inspector in its kind's layout.

    A form passed in is one the user just sent back with errors. Each other form starts empty.
    """
    # The id of a Contact absorbed in a merge gives the kept Contact. Read the rest by its id.
    contact = crm.get_contact(contact_id)
    # A reader who may not see the kind gets the person layout, so the layout can't hint at it.
    kind = contact.fields.get("kind", Contact.Kind.PERSON)
    relationships = crm.contact_relationships(contact.id)
    pane = _list_pane(request, crm, contact)
    counts = {NOTES: len(contact.notes), RELATIONSHIPS: len(relationships)}
    context = {
        **pane,
        "contact": contact,
        "tab": tab,
        "tabs": shown_tabs(contact.id, tab, counts, pane["query_suffix"]),
        "sections": arrange(crm, contact, crm.contact_layout(kind)),
        "key_figures": key_figure_row(crm, contact, crm.contact_key_figures(kind)),
        "tags": crm.contact_tags(contact.id),
        "relationships": relationships,
        # Relationship ids rise as they are added, so the highest ids are the newest.
        "newest_relationships": sorted(
            relationships, key=lambda link: link.relationship_id, reverse=True
        )[:OVERVIEW_RELATIONSHIP_COUNT],
        "note_form": note_form or NoteForm(),
        "tag_form": tag_form or TagForm(),
        "can_write_sensitive": crm.can_read_sensitive(),
        "can_erase": CONTACT_ERASE in crm.permissions(),
    }
    return render(request, "core/contact.html", context)
