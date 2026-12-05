"""The normalized forms of Contact details that search and matching compare, as SQL expressions.

Each key function takes a column, such as `F("phone")`, or an input, such as `Value("...")`.
Matching applies the same function to both sides, so one rule decides what counts as the same,
and `Contact`'s expression indexes use it too. A key that is blank or too short to tell two
people apart is NULL, which never equals anything.
"""

from __future__ import annotations

from django.db.models import F, Func, Value
from django.db.models.functions import Lower, NullIf, Trim

type Operand = F | Value

# A ZIP's first five digits, so "76104-2231" and "76104" are the same ZIP.
ZIP_PATTERN = r"^\d{5}"

# A phone's last seven to ten digits, so "+1 817 555 0100" is "(817) 555-0100". Fewer than
# seven digits can't tell two people apart.
PHONE_PATTERN = r"\d{7,10}$"


def digits_of(value: Operand) -> Func:
    """The value with everything but its digits removed."""
    return Func(value, Value(r"\D"), Value(""), Value("g"), function="regexp_replace")


def email_key(value: Operand) -> Func:
    """The email in lowercase without surrounding spaces."""
    return NullIf(Lower(Trim(value)), Value(""))


def name_key(value: Operand) -> Func:
    """The name in lowercase, each run of whitespace one space, none at either end."""
    single_spaced = Func(value, Value(r"\s+"), Value(" "), Value("g"), function="regexp_replace")
    return NullIf(Lower(Trim(single_spaced)), Value(""))


def zip_key(value: Operand) -> Func:
    return _first_match(digits_of(value), ZIP_PATTERN)


def phone_key(value: Operand) -> Func:
    return _first_match(digits_of(value), PHONE_PATTERN)


def _first_match(value: Func, pattern: str) -> Func:
    """The part of the value the regular expression matches, or NULL when it matches none."""
    return Func(value, Value(pattern), function="substring")
