"""The query behind `Crm.search_contacts`: which Contacts a staff member's search text finds."""

from __future__ import annotations

import re

from django.db.models import Exists, F, Func, OuterRef, Q, QuerySet, Value

from patron.core.models import Contact, Tag

# The most Contacts one search returns. A short query such as "a" matches most of the
# table, and a phone can't show thousands of rows, so staff narrow the search instead.
SEARCH_RESULT_LIMIT = 50

# Characters people type in a phone number besides its digits.
PHONE_PUNCTUATION = re.compile(r"[\s().+-]")


def contacts_matching(query: str) -> QuerySet[Contact]:
    """Find Contacts by name, preferred name, email, phone, or tag, sorted by name.

    Name, preferred name, and email match any part, in any letter case. A tag matches its
    whole name, in any letter case. A query of only digits and phone punctuation also matches
    phone numbers by their digits, so "8175550100" finds "(817) 555-0100". A blank query
    finds nothing.
    """
    query = query.strip()
    if not query:
        return Contact.objects.none()
    matches = (
        Q(name__icontains=query)
        | Q(preferred_name__icontains=query)
        | Q(email__icontains=query)
        | Q(Exists(Tag.objects.filter(contact=OuterRef("pk"), name__iexact=query)))
    )
    phone_digits = PHONE_PUNCTUATION.sub("", query)
    if phone_digits.isdigit():
        matches |= Q(phone_digits__contains=phone_digits)
    contacts = Contact.objects.annotate(phone_digits=_digits_of("phone"))
    return contacts.filter(matches).order_by("name", "id")[:SEARCH_RESULT_LIMIT]


def _digits_of(field_name: str) -> Func:
    """The field's value with everything but its digits removed, computed in PostgreSQL."""
    return Func(F(field_name), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
