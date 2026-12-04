"""Find one record by id, and the errors that say no record has it."""

from __future__ import annotations

from django.db.models import Model, QuerySet
from django.http import Http404


class NotFoundError(Http404):
    """No record of the requested kind has the requested id.

    It subclasses Django's `Http404`, so a page that lets it escape answers 404.
    """


class ContactNotFoundError(NotFoundError):
    """No Contact has the requested id."""


def find_record[Record: Model](
    records: QuerySet[Record], record_id: int, not_found: type[NotFoundError]
) -> Record:
    try:
        return records.get(pk=record_id)
    except records.model.DoesNotExist as error:
        raise not_found(record_id) from error
