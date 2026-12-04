"""The widgets plugin's own table. A plugin may query its own tables directly."""

from __future__ import annotations

from django.db import models


class Widget(models.Model):
    """One widget. It exists only so the tests have plugin data to keep, export, and delete."""

    name = models.CharField(max_length=100)

    class Meta:
        db_table = "widgets"

    def __str__(self) -> str:
        return self.name
