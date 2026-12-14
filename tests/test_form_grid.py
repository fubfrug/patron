"""Form pages put their fields on the `.fields` grid, and checkbox lists on their own grid."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

import pytest
from django.test import Client

from tests.test_page_style import PATRON_ROOT, SIGNED_IN_PAGES

# The signed-in pages whose record column holds a form, by URL name.
FORM_PAGES = [
    "contact_fields",
    "contact_layout",
    "new_role",
    "role",
    "new_group",
    "group",
    "invitations",
    "csv_import",
    "plugin",
    "two_step",
    "new_contact",
    "edit_contact",
    "donations:record_donation",
    "donations:joint_check",
    "donations:record_refund",
    "donations:void_donation",
    "donations:deposit_batches",
    "donations:deposit_batch",
]
# Templates that render a whole form with `as_div` but keep it off the grid, and why.
OFF_THE_GRID = {
    "tags_panel.html": "the inspector is one narrow column",
}
WRAPPED_FORM = re.compile(r'<div class="fields">\{\{ \w+\.as_div \}\}</div>')
# Elements that never have a closing tag, so the parser does not keep them open.
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source"}
# A form that lays out its own row, such as a search field and its button, does not use the grid.
OWN_LAYOUT_FORMS = {"inline", "search"}


@dataclass(frozen=True)
class Element:
    tag: str
    classes: frozenset[str]


@dataclass(frozen=True)
class Field:
    """A form control that a person fills in, with the elements around it, outermost first."""

    name: str
    input_type: str
    ancestors: tuple[Element, ...]

    def is_on_the_grid(self) -> bool:
        return any(
            element.tag == "div" and "fields" in element.classes for element in self.ancestors
        )


class FieldFinder(HTMLParser):
    """Collect the fields of a page, each with the elements that hold it."""

    def __init__(self) -> None:
        super().__init__()
        self.open_elements: list[Element] = []
        self.fields: list[Field] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in {"input", "select", "textarea"}:
            self._add_field(tag, attributes)
        if tag in VOID_TAGS:
            return
        classes = frozenset((attributes.get("class") or "").split())
        self.open_elements.append(Element(tag, classes))

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        while self.open_elements and self.open_elements.pop().tag != tag:
            pass

    def _add_field(self, tag: str, attributes: dict[str, str | None]) -> None:
        input_type = attributes.get("type") or tag
        if input_type in {"hidden", "submit"}:
            return
        name = attributes.get("name") or ""
        self.fields.append(Field(name, input_type, tuple(self.open_elements)))


def fields_of(page: str) -> list[Field]:
    finder = FieldFinder()
    finder.feed(page)
    return finder.fields


def has_its_own_layout(field: Field) -> bool:
    return any(
        element.tag == "form" and element.classes & OWN_LAYOUT_FORMS for element in field.ancestors
    )


@pytest.mark.parametrize("name", FORM_PAGES)
def test_each_form_page_renders_its_fields_inside_the_grid(
    name: str, admin_client: Client, page_records: dict[str, int]
) -> None:
    response = admin_client.get(SIGNED_IN_PAGES[name].format(**page_records))

    assert response.status_code == 200
    fields = [field for field in fields_of(response.text) if not has_its_own_layout(field)]
    assert fields, "the page has no form fields to check"
    for field in fields:
        assert field.is_on_the_grid(), field.name


def test_every_template_puts_a_whole_form_on_the_grid() -> None:
    """Some form pages render only after a POST or signed out, so check every template too."""
    templates = sorted(PATRON_ROOT.glob("**/templates/**/*.html"))

    for path in templates:
        if path.name in OFF_THE_GRID:
            continue
        for line in path.read_text().splitlines():
            if ".as_div" in line:
                assert WRAPPED_FORM.search(line), path


def test_the_sensitive_fields_list_renders_inside_its_grid(admin_client: Client) -> None:
    """The stylesheet puts each fieldset's list of checkboxes on a grid of its own.

    Django renders the list as `fieldset > div > div > label > input`. The stylesheet's
    checkbox list rule selects that `div` by this shape, so the test checks the shape.
    """
    page = admin_client.get("/setup/fields/").text

    sensitive = [field for field in fields_of(page) if field.name == "sensitive"]

    assert len(sensitive) > 1
    for field in sensitive:
        assert field.input_type == "checkbox"
        assert [element.tag for element in field.ancestors[-4:]] == [
            "fieldset",
            "div",
            "div",
            "label",
        ]
        assert field.is_on_the_grid()
