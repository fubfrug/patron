"""Edit mode of the Contact page: the form, and where each of its inputs goes on the page.

A new Contact and an edited Contact use the Contact page itself. Each field is an input where
its value shows on the saved page: the name in the header, each placed field in its inspector
section, and every other field under "Other fields" in the Overview. Writes go through `Crm`.
"""

from __future__ import annotations

from dataclasses import dataclass

from django import forms
from django.http import QueryDict

from patron.core.contact_fields import (
    CORE_CONTACT_FIELDS,
    CUSTOM_VALUE_MAX_LENGTH,
    custom_field_labels,
)
from patron.core.contact_layout import SectionSpec
from patron.core.crm import Crm
from patron.core.models import Contact

# The fields the header holds. A new Contact's header also holds the kind, as a switch.
HEADER_FIELDS = ("name", "preferred_name")
NEW_CONTACT_HEADER_FIELDS = ("kind", *HEADER_FIELDS)

# The button that shows the other kind's layout without saving. Its name has a hyphen, so no
# Contact field, whose name is a Python identifier, can share it.
SHOW_KIND_BUTTON = "show-kind"

# The first note's fields carry this prefix, so they never share a name with a Contact field.
FIRST_NOTE_PREFIX = "note"

# The "Check first:" notice's Save anyway button, and the hidden input that names each Contact
# the notice showed. Their names have a hyphen, so no Contact field can share them.
SAVE_ANYWAY_BUTTON = "save-anyway"
CHECKED_MATCH_INPUT = "checked-match"


def contact_form_class(crm: Crm, *, kind_switch: bool = False) -> type[forms.ModelForm]:
    """Return a form for the Contact fields the actor may write. `Crm` does the write.

    The core fields come from the model. Each custom field is a text box after them. With
    `kind_switch`, the kind is a Person or Organization switch that starts on Person.
    """
    writable = crm.writable_contact_fields()
    core_form = forms.modelform_factory(
        Contact,
        fields=[name for name in writable if name in CORE_CONTACT_FIELDS],
        # Two lines fit most street addresses, and the box keeps the inspector short.
        widgets={"street_address": forms.Textarea(attrs={"rows": 2})},
    )
    declared: dict[str, forms.Field] = {
        name: forms.CharField(label=label, max_length=CUSTOM_VALUE_MAX_LENGTH, required=False)
        for name, label in custom_field_labels().items()
        if name in writable
    }
    if kind_switch and "kind" in writable:
        declared["kind"] = forms.ChoiceField(
            label="Kind",
            choices=Contact.Kind.choices,
            initial=Contact.Kind.PERSON,
            widget=forms.RadioSelect,
        )
    return type("ContactForm", (core_form,), declared)


@dataclass(frozen=True)
class InputSection:
    """One inspector section in edit mode: its title, and an input for each field it places."""

    title: str
    inputs: tuple[forms.BoundField, ...]


@dataclass(frozen=True)
class PlacedInputs:
    """Every input of the Contact form, in the place it goes on the Contact page."""

    header: tuple[forms.BoundField, ...]
    sections: tuple[InputSection, ...]
    other: tuple[forms.BoundField, ...]


def place_inputs(
    form: forms.Form, layout: tuple[SectionSpec, ...], header_fields: tuple[str, ...]
) -> PlacedInputs:
    """Place each input of the form: in the header, in its layout section, or under "Other fields."

    A section shows only the fields the form has, so a field the reader may not write is
    left out, and a section left with no input is left out too. A panel has no input.
    """
    header = tuple(name for name in header_fields if name in form.fields)
    placed = set(header)
    sections = []
    for title, item_names in layout:
        names = [name for name in item_names if name in form.fields and name not in placed]
        placed.update(names)
        if names:
            sections.append(InputSection(title, tuple(form[name] for name in names)))
    other = tuple(form[name] for name in form.fields if name not in placed)
    return PlacedInputs(tuple(form[name] for name in header), tuple(sections), other)


def chosen_kind(form: forms.Form) -> str:
    """Return the kind the form's switch shows, or Person when the form has no valid kind."""
    if "kind" not in form.fields:
        return Contact.Kind.PERSON
    kind = form["kind"].value()
    return kind if kind in Contact.Kind.values else Contact.Kind.PERSON


def typed_values(form: forms.Form) -> dict[str, object]:
    """Return what the user typed in a bound form, by field name, to start an unbound form.

    A form started from these values shows them without checking them, so a kind switch
    shows no errors.
    """
    return {name: form[name].data for name in form.fields}


def checked_match_ids(post: QueryDict) -> frozenset[int]:
    """Return the ids of the Contacts staff checked, if they pressed Save anyway.

    Save Contact checks again for every match. A value that is not an id is left out, so its
    Contact shows in the notice again.
    """
    if SAVE_ANYWAY_BUTTON not in post:
        return frozenset()
    values = post.getlist(CHECKED_MATCH_INPUT)
    return frozenset(int(value) for value in values if value.isascii() and value.isdigit())
