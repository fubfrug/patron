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

from patron.core.contact_editing import (
    CHECKED_MATCH_INPUT,
    FIRST_NOTE_PREFIX,
    HEADER_FIELDS,
    NEW_CONTACT_HEADER_FIELDS,
    SAVE_ANYWAY_BUTTON,
    SHOW_KIND_BUTTON,
    checked_match_ids,
    chosen_kind,
    contact_form_class,
    place_inputs,
    typed_values,
)
from patron.core.contact_layout import arrange, key_figure_row
from patron.core.contact_merge import kept_contact_id
from patron.core.contact_record import ContactRecord
from patron.core.contact_search import SEARCH_RESULT_LIMIT
from patron.core.contact_tabs import (
    NOTES,
    OVERVIEW,
    RELATIONSHIPS,
    ContactTab,
    new_contact_tabs,
    shown_tabs,
)
from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors
from patron.core.matching_operations import PossibleMatch
from patron.core.models import Contact, Tag
from patron.core.permissions import CONTACT_ERASE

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


class FirstNoteForm(NoteForm):
    """A new Contact's optional first note. `Crm` saves it with the Contact, or neither."""

    text = forms.CharField(
        label="Note",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Optional. Why you are adding this Contact, such as where you met them.",
    )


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
def new_contact_page(request: HttpRequest) -> HttpResponse:
    """Create a Contact on the Contact page in edit mode, with an optional first note.

    The Show button of the kind switch reloads the page in the chosen kind's layout, with
    what the user typed kept and nothing saved.

    Save Contact checks for a Suggested match first. If the details match or resemble an
    existing Contact, the page shows again with a "Check first:" notice that names each one,
    and nothing is saved. Save anyway saves the Contact and records each Suggested match.
    """
    crm = Crm(request.user)
    form_class = contact_form_class(crm, kind_switch=True)
    form = form_class(request.POST or None)
    note_form = FirstNoteForm(request.POST or None, prefix=FIRST_NOTE_PREFIX)
    if request.method != "POST":
        return _render_new_contact(request, crm, form, note_form)
    if SHOW_KIND_BUTTON in request.POST:
        form = form_class(initial=typed_values(form))
        note_form = FirstNoteForm(initial=typed_values(note_form), prefix=FIRST_NOTE_PREFIX)
        return _render_new_contact(request, crm, form, note_form, kind_switched=True)
    if not note_form.is_valid():
        return _render_new_contact(request, crm, form, note_form)
    note = note_form.cleaned_data
    check = save_or_add_errors(
        form,
        lambda data: crm.create_contact_after_check(
            data,
            first_note=note["text"],
            note_sensitive=note["sensitive"],
            checked_ids=checked_match_ids(request.POST),
        ),
    )
    if check is not None and check.contact is not None:
        return redirect("contact", contact_id=check.contact.id)
    matches = check.matches if check is not None else ()
    return _render_new_contact(request, crm, form, note_form, matches=matches)


@login_required
def edit_contact_page(request: HttpRequest, contact_id: int) -> HttpResponse:
    """Edit a Contact on its own page. Only the fields the user changed are written."""
    crm = Crm(request.user)
    contact = crm.get_contact(contact_id)
    contact_url = reverse("contact", args=[contact.id]) + _query_suffix(request)
    form = contact_form_class(crm)(request.POST or None, initial=dict(contact.fields))
    saved = save_or_add_errors(
        form,
        lambda data: crm.update_contact(
            contact.id, {name: data[name] for name in form.changed_data}
        ),
    )
    if saved is not None:
        return redirect(contact_url)
    context = {
        **_contact_frame(request, crm, contact, OVERVIEW),
        "heading": f"Edit {contact.heading}",
        "inputs": place_inputs(form, crm.contact_layout(_layout_kind(contact)), HEADER_FIELDS),
        "form": form,
        "cancel_url": contact_url,
    }
    return render(request, "core/contact_edit.html", context)


def _render_new_contact(
    request: HttpRequest,
    crm: Crm,
    form: forms.Form,
    note_form: FirstNoteForm,
    *,
    kind_switched: bool = False,
    matches: tuple[PossibleMatch, ...] = (),
) -> HttpResponse:
    """Show the new Contact page in the layout of the kind its switch shows.

    `matches` are the existing Contacts the "Check first:" notice names.
    """
    layout = crm.contact_layout(chosen_kind(form))
    context = {
        "heading": "New Contact",
        "tabs": new_contact_tabs(request.path),
        "inputs": place_inputs(form, layout, NEW_CONTACT_HEADER_FIELDS),
        "form": form,
        "note_form": note_form,
        "can_write_sensitive": crm.can_read_sensitive(),
        # The switch's Show button, when the reader may set the kind.
        "show_kind_button": SHOW_KIND_BUTTON if "kind" in form.fields else "",
        "kind_switched": kind_switched,
        "matches": matches,
        "save_anyway_button": SAVE_ANYWAY_BUTTON,
        "checked_match_input": CHECKED_MATCH_INPUT,
        "cancel_url": reverse("search"),
    }
    return render(request, "core/contact_edit.html", context)


def _layout_kind(contact: ContactRecord) -> str:
    """Return the kind whose layout the Contact shows.

    A reader who may not see the kind gets the person layout, so the layout can't hint at it.
    """
    return str(contact.fields.get("kind", Contact.Kind.PERSON))


def _contact_frame(
    request: HttpRequest, crm: Crm, contact: ContactRecord, tab: ContactTab
) -> dict[str, object]:
    """Return what every page of a saved Contact shows around the record: the list pane of
    the search the user came from, and the tabs with their counts."""
    relationships = crm.contact_relationships(contact.id)
    pane = _list_pane(request, crm, contact)
    counts = {NOTES: len(contact.notes), RELATIONSHIPS: len(relationships)}
    return {
        **pane,
        "contact": contact,
        "relationships": relationships,
        "tabs": shown_tabs(contact.id, tab, counts, pane["query_suffix"]),
    }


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
    kind = _layout_kind(contact)
    frame = _contact_frame(request, crm, contact, tab)
    relationships = frame["relationships"]
    context = {
        **frame,
        "tab": tab,
        "sections": arrange(crm, contact, crm.contact_layout(kind)),
        "key_figures": key_figure_row(crm, contact, crm.contact_key_figures(kind)),
        "tags": crm.contact_tags(contact.id),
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
