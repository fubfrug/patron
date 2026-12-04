"""The query behind `Crm.search_contacts`: which Contacts a staff member's search text finds."""

from __future__ import annotations

import re

from django.db.models import Exists, F, Func, OuterRef, Q, QuerySet, Value

from patron.core.models import Contact, Tag

# The most Contacts one search returns. A short query such as "a" matches most of the
# table, and a phone can't show thousands of rows, so staff narrow the search instead.
SEARCH_RESULT_LIMIT = 50

# The Contact fields a search matches anywhere inside, in any letter case.
TEXT_FIELDS = frozenset({"name", "preferred_name", "email"})

# Characters people type in a phone number besides its digits.
PHONE_PUNCTUATION = re.compile(r"[\s().+-]")


def contacts_matching(query: str, hidden_fields: frozenset[str]) -> QuerySet[Contact]:
    """Find Contacts by name, preferred name, email, phone, or tag.

    Name, preferred name, and email match any part, in any letter case. A tag matches its
    whole name, in any letter case. A query of only digits and phone punctuation also matches
    phone numbers by their digits, so "8175550100" finds "(817) 555-0100". A blank query
    finds nothing.

    A field in `hidden_fields` is never matched, so a search can't reveal what a reader may
    not see. For the same reason, results sort by name only when the name is visible.
    """
    query = query.strip()
    if not query:
        return Contact.objects.none()
    matches = Q(Exists(Tag.objects.filter(contact=OuterRef("pk"), name__iexact=query)))
    for field_name in TEXT_FIELDS - hidden_fields:
        matches |= Q(**{f"{field_name}__icontains": query})
    phone_digits = PHONE_PUNCTUATION.sub("", query)
    if phone_digits.isdigit() and "phone" not in hidden_fields:
        matches |= Q(phone_digits__contains=phone_digits)
    order = ("id",) if "name" in hidden_fields else ("name", "id")
    contacts = Contact.objects.annotate(phone_digits=_digits_of("phone"))
    return contacts.filter(matches).order_by(*order)[:SEARCH_RESULT_LIMIT]


def _digits_of(field_name: str) -> Func:
    """The field's value with everything but its digits removed, computed in PostgreSQL."""
    return Func(F(field_name), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
