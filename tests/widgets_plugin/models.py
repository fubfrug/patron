"""The widgets plugin's own tables. A plugin may query its own tables directly."""

from __future__ import annotations

from django.db import models

from patron.core.models import Contact


class WidgetShelf(models.Model):
    """A shelf of widgets. Deleting a shelf deletes its widgets."""

    name = models.CharField(max_length=100)

    class Meta:
        db_table = "widget_shelves"

    def __str__(self) -> str:
        return self.name


class WidgetLabel(models.Model):
    """A label on a widget, which may refine a parent label.

    Both links protect, and the shelf's cascade reaches widgets. So removing the plugin must
    work whatever order the models are declared in and whatever their links do.
    """

    widget = models.ForeignKey("Widget", on_delete=models.PROTECT, related_name="+")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    text = models.CharField(max_length=100)

    class Meta:
        db_table = "widget_labels"

    def __str__(self) -> str:
        return self.text


class Widget(models.Model):
    """One widget, which may belong to a Contact.

    It exists so the tests have plugin data to keep, export, delete, and move in a merge.
    `PROTECT` makes a merge fail, instead of losing the widget, when no handler moves it.
    """

    name = models.CharField(max_length=100)
    shelf = models.ForeignKey(
        WidgetShelf, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    contact = models.ForeignKey(
        Contact, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        db_table = "widgets"

    def __str__(self) -> str:
        return self.name
