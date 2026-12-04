"""`Crm`: the core's typed interface, obtained for one actor (ADR 0006).

Every core operation goes through a `Crm`. A write validates its input, then runs inside a
transaction that names the actor, so the audit triggers can record who made the change.
"""

from __future__ import annotations

from collections.abc import Mapping

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import QuerySet

from patron.core.audit_actor import audited_transaction
from patron.core.models import AuditEntry, Contact

# The Contact fields staff may set, in the order the pages show them. A new column stays
# out of reach of staff until it is added here.
EDITABLE_CONTACT_FIELDS = (
    "kind",
    "name",
    "preferred_name",
    "form_of_address",
    "email",
    "phone",
    "street_address",
    "city",
    "state",
    "postal_code",
    "preferred_contact_method",
    "do_not_contact",
)


class ContactNotFoundError(Exception):
    """No Contact has the requested id."""


class Crm:
    """Core operations, each performed as one actor."""

    def __init__(self, actor: User) -> None:
        self._audit_actor = f"user:{actor.pk}"

    def create_contact(self, fields: Mapping[str, object]) -> Contact:
        _refuse_uneditable_fields(fields)
        contact = Contact(**fields)
        contact.full_clean()
        with audited_transaction(self._audit_actor):
            contact.save()
        return contact

    def update_contact(self, contact_id: int, changes: Mapping[str, object]) -> Contact:
        """Change the given fields of one Contact and leave the rest as they are."""
        _refuse_uneditable_fields(changes)
        with audited_transaction(self._audit_actor):
            contact = _find_contact(Contact.objects.select_for_update(), contact_id)
            for field_name, value in changes.items():
                setattr(contact, field_name, value)
            contact.full_clean()
            contact.save(update_fields=list(changes))
        return contact

    def get_contact(self, contact_id: int) -> Contact:
        return _find_contact(Contact.objects.all(), contact_id)

    def contact_history(self, contact_id: int) -> list[AuditEntry]:
        """Return the audit trail of one Contact, oldest first."""
        return list(AuditEntry.objects.filter(contact_id=contact_id).order_by("sequence"))


def _find_contact(contacts: QuerySet[Contact], contact_id: int) -> Contact:
    try:
        return contacts.get(pk=contact_id)
    except Contact.DoesNotExist as error:
        raise ContactNotFoundError(contact_id) from error


def _refuse_uneditable_fields(fields: Mapping[str, object]) -> None:
    uneditable = set(fields) - set(EDITABLE_CONTACT_FIELDS)
    if uneditable:
        raise ValidationError({name: "Staff cannot set this field." for name in uneditable})
