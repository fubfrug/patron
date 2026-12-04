"""A refusal from `Crm` shows on the form that asked for the change."""

from __future__ import annotations

from django import forms
from django.core.exceptions import ValidationError

from patron.core.crm_form_errors import save_or_add_errors


class NameForm(forms.Form):
    name = forms.CharField()


def _refuse(error: ValidationError) -> object:
    def save(data: dict[str, object]) -> object:
        raise error

    return save


def test_a_refusal_of_a_field_on_the_form_shows_beside_that_field() -> None:
    form = NameForm({"name": "Ada"})

    saved = save_or_add_errors(form, _refuse(ValidationError({"name": "Taken."})))

    assert saved is None
    assert form.errors == {"name": ["Taken."]}


def test_a_refusal_of_a_field_the_form_lacks_shows_above_the_form() -> None:
    form = NameForm({"name": "Ada"})

    refusal = ValidationError({"name": "Taken.", "phone": "This field cannot be blank."})
    saved = save_or_add_errors(form, _refuse(refusal))

    assert saved is None
    assert form.errors["name"] == ["Taken."]
    assert form.non_field_errors() == ["This field cannot be blank."]


def test_a_refusal_without_a_field_shows_above_the_form() -> None:
    form = NameForm({"name": "Ada"})

    save_or_add_errors(form, _refuse(ValidationError("Not now.")))

    assert form.non_field_errors() == ["Not now."]


def test_a_valid_form_returns_what_crm_saved() -> None:
    form = NameForm({"name": "Ada"})

    assert save_or_add_errors(form, lambda data: data["name"]) == "Ada"
