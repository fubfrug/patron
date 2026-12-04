"""The fields a Contact has: the core's columns, then the custom fields an Admin added.

A custom field's value lives in `Contact.custom_values`, keyed by the custom field's name.
Everywhere else, a custom field is named and handled exactly like a core field.
"""

from __future__ import annotations

from collections.abc import Mapping

from django.core.exceptions import ValidationError

from patron.core.models import Contact, CustomField

# The core Contact fields staff may set, in the order the forms show them. A new column stays
# out of reach of staff until it is added here.
CORE_CONTACT_FIELDS = (
    "kind",
    "name",
    "preferred_name",
    "form_of_address",
    "email",
    "phone",
    "street_address",
    "city",
    "state",
    "postal_code",
    "preferred_contact_method",
    "do_not_contact",
)

CUSTOM_VALUE_MAX_LENGTH = 200


def custom_field_labels() -> dict[str, str]:
    """Return each custom field's label by its name, oldest field first."""
    return dict(CustomField.objects.order_by("id").values_list("name", "label"))


def custom_field_names() -> tuple[str, ...]:
    return tuple(custom_field_labels())


def contact_field_names() -> tuple[str, ...]:
    """Return every field staff may set: the core fields, then custom fields, oldest first."""
    return CORE_CONTACT_FIELDS + custom_field_names()


def field_value(contact: Contact, field_name: str) -> object:
    if field_name in CORE_CONTACT_FIELDS:
        return getattr(contact, field_name)
    return contact.custom_values.get(field_name, "")


def set_field_values(contact: Contact, fields: Mapping[str, object]) -> list[str]:
    """Set the given fields on a Contact in memory, and return the columns that changed.

    An empty custom value removes the custom field's key, so `custom_values` holds only
    values someone filled in.
    """
    custom_values = dict(contact.custom_values)
    columns = []
    for field_name, value in fields.items():
        if field_name in CORE_CONTACT_FIELDS:
            setattr(contact, field_name, value)
            columns.append(field_name)
            continue
        _check_custom_value(field_name, value)
        custom_values[field_name] = value
        if not value:
            del custom_values[field_name]
    if custom_values != contact.custom_values:
        contact.custom_values = custom_values
        columns.append("custom_values")
    return columns


def _check_custom_value(field_name: str, value: object) -> None:
    if not isinstance(value, str):
        raise ValidationError({field_name: "A custom field holds text."})
    if len(value) > CUSTOM_VALUE_MAX_LENGTH:
        message = f"Use at most {CUSTOM_VALUE_MAX_LENGTH} characters."
        raise ValidationError({field_name: message})
