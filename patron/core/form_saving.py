"""Save a page's form through `Crm`, and show a refusal from `Crm` on that form."""

from __future__ import annotations

from collections.abc import Callable

from django import forms
from django.core.exceptions import ValidationError


def save_or_add_errors[Saved](
    form: forms.Form, save: Callable[[dict[str, object]], Saved]
) -> Saved | None:
    """Save a bound, valid form through `Crm`. Show a refusal from `Crm` on the form.

    Returns None when there is nothing saved: an unbound form, an invalid one, or a refusal.
    A save that succeeds but returns nothing also returns None, so such a caller checks
    `form.errors` instead.
    """
    if not form.is_valid():
        return None
    try:
        return save(form.cleaned_data)
    except ValidationError as error:
        form.add_error(None, error)
        return None
