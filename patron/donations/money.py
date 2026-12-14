"""How Donations shows an amount of money."""

from __future__ import annotations

from decimal import Decimal


def dollars(amount: Decimal) -> str:
    """Show an amount in US dollars with cents, such as `$1,250.00`."""
    return f"${amount:,.2f}"
