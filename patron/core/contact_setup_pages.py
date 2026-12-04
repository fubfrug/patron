"""Admin pages that add custom fields, mark fields Sensitive, and arrange the Contact page.

Every page calls `Crm` before it shows anything, so an actor without `core:access.manage`
gets the plain 403 page.
"""

from __future__ import annotations

from collections.abc import Sequence

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from patron.core.contact_layout import SectionSpec, offered_items
from patron.core.contact_setup import FieldSetting
from patron.core.crm import Crm
from patron.core.crm_form_errors import save_or_add_errors
from patron.core.models import Contact
from patron.core.permissions import ACCESS_MANAGE

LAYOUT_HELP = (
    "Start each section with a line such as # Reach her. Under it, put one item name per line,"
    " in the order the page shows them. An item that is in no section is not shown."
)


class CustomFieldForm(forms.Form):
    name = forms.CharField(
        help_text="Lowercase letters, digits, and underscores, such as precinct."
        " Imports and the history use this name."
    )
    label = forms.CharField(help_text="What the Contact page shows, such as Precinct.")


class SensitiveFieldsForm(forms.Form):
    sensitive = forms.MultipleChoiceField(
        label="Sensitive fields", widget=forms.CheckboxSelectMultiple, required=False
    )

    def __init__(self, fields: list[FieldSetting], *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.fields["sensitive"].choices = [(field.name, field.label) for field in fields]


class LayoutForm(forms.Form):
    layout = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 20}), help_text=LAYOUT_HELP, required=False
    )

    def clean_layout(self) -> list[SectionSpec]:
        return parse_layout(self.cleaned_data["layout"])


@login_required
def contact_fields_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    fields = crm.field_settings()
    form = CustomFieldForm(request.POST or None)
    if save_or_add_errors(form, lambda data: crm.add_custom_field(**data)) is not None:
        return redirect("contact_fields")
    sensitive_form = SensitiveFieldsForm(
        fields, initial={"sensitive": [field.name for field in fields if field.is_sensitive]}
    )
    return _render_fields(request, fields, form, sensitive_form)


@login_required
@require_POST
def sensitive_fields_page(request: HttpRequest) -> HttpResponse:
    crm = Crm(request.user)
    fields = crm.field_settings()
    form = SensitiveFieldsForm(fields, request.POST)
    saved = save_or_add_errors(form, lambda data: crm.set_sensitive_fields(data["sensitive"]))
    if saved is not None:
        return redirect("contact_fields")
    return _render_fields(request, fields, CustomFieldForm(), form)


def _render_fields(
    request: HttpRequest,
    fields: list[FieldSetting],
    form: CustomFieldForm,
    sensitive_form: SensitiveFieldsForm,
) -> HttpResponse:
    context = {"fields": fields, "form": form, "sensitive_form": sensitive_form}
    return render(request, "core/contact_fields.html", context)


@login_required
def contact_layout_page(request: HttpRequest, kind: str) -> HttpResponse:
    crm = Crm(request.user)
    crm.require(ACCESS_MANAGE)
    if kind not in Contact.Kind.values:
        raise Http404(kind)
    initial = {"layout": layout_text(crm.contact_layout(kind))}
    form = LayoutForm(request.POST or None, initial=initial)
    saved = save_or_add_errors(form, lambda data: crm.set_contact_layout(kind, data["layout"]))
    if saved is not None:
        return redirect("contact_layout", kind=kind)
    context = {
        "form": form,
        "kind_label": Contact.Kind(kind).label,
        "offered": offered_items().values(),
    }
    return render(request, "core/contact_layout.html", context)


def parse_layout(text: str) -> list[SectionSpec]:
    """Read a layout from its text: `# Title` lines start sections, other lines name items."""
    sections: list[tuple[str, list[str]]] = []
    for line in (line.strip() for line in text.splitlines()):
        if not line:
            continue
        if line.startswith("#"):
            sections.append((line.lstrip("#").strip(), []))
            continue
        if not sections:
            raise ValidationError("Start the layout with a section title, such as # Details.")
        sections[-1][1].append(line)
    return [(title, tuple(item_names)) for title, item_names in sections]


def layout_text(layout: Sequence[SectionSpec]) -> str:
    """Write a layout as the text `parse_layout` reads, with a blank line between sections."""
    return "\n\n".join("\n".join([f"# {title}", *item_names]) for title, item_names in layout)
