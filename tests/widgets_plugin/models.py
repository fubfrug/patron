"""The widgets plugin's own table. A plugin may query its own tables directly."""

from __future__ import annotations

from django.db import models

from patron.core.models import Contact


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
