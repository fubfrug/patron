"""Show a refusal from `Crm` on the form that asked for the change."""

from __future__ import annotations

from collections.abc import Callable

from django import forms
from django.core.exceptions import ValidationError


def save_or_add_errors[Saved](
    form: forms.Form, save: Callable[[dict[str, object]], Saved]
) -> Saved | None:
    """Save a bound, valid form through `Crm`. Show a refusal from `Crm` on the form.

    Returns None when there is nothing saved: an unbound form, an invalid one, or a refusal.
    """
    if not form.is_valid():
        return None
    try:
        return save(form.cleaned_data)
    except ValidationError as error:
        _add_refusal(form, error)
        return None


def _add_refusal(form: forms.Form, error: ValidationError) -> None:
    """Show each message beside its field, or above the form when the form has no such field.

    `Crm` can refuse a field the form leaves out, such as a required Sensitive field the user
    may not write. Django raises `ValueError` if `add_error` names a field the form lacks.
    """
    if not hasattr(error, "error_dict"):
        form.add_error(None, error)
        return
    for field_name, field_errors in error.error_dict.items():
        form.add_error(field_name if field_name in form.fields else None, field_errors)
