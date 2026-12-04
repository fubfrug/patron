"""The widgets plugin's own tables. A plugin may query its own tables directly."""

from __future__ import annotations

from django.db import models

from patron.core.models import Contact


class WidgetLabel(models.Model):
    """A label on a widget.

    It is declared before `Widget` and protects its link, so removing the plugin must delete
    labels before widgets, whatever order the models are declared in.
    """

    widget = models.ForeignKey("Widget", on_delete=models.PROTECT, related_name="+")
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
    contact = models.ForeignKey(
        Contact, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        db_table = "widgets"

    def __str__(self) -> str:
        return self.name
