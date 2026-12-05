"""The widgets plugin's operations. Each one checks its Permission through `Crm` first."""

from __future__ import annotations

from patron.core.crm import Crm
from tests.widgets_plugin.models import Widget

WIDGET_READ = "widgets:widget.read"
WIDGET_WRITE = "widgets:widget.write"


def add_widget(crm: Crm, name: str) -> None:
    crm.require(WIDGET_WRITE)
    Widget.objects.create(name=name)


def widget_names(crm: Crm) -> list[str]:
    crm.require(WIDGET_READ)
    return list(Widget.objects.order_by("name").values_list("name", flat=True))


def keep_widgets(contact_id: int) -> None:
    """The plugin's erase handler. A widget holds no personal details, so erasure keeps it."""


def move_widgets(kept_id: int, absorbed_id: int) -> None:
    """The plugin's merge handler: the kept Contact takes the absorbed Contact's widgets."""
    Widget.objects.filter(contact_id=absorbed_id).update(contact_id=kept_id)
