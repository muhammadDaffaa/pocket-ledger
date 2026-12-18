"""Telegram presentation-only Indonesian Rupiah formatting (TG-UX-01).

Standard: ``Rp1.487.500`` (dot thousands separator, no space),
``-Rp12.500`` for negatives, ``Rp0`` for zero. Fractional Decimal
values keep sen precision with a comma decimal separator, e.g.
``Rp12.500,50``. Missing/invalid amounts render as ``Rp-`` instead of
raising, so a malformed API payload cannot break a menu reply.

This module never mutates numeric payloads and performs no financial
calculation; callers pass the already-computed amount for display.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

MISSING_AMOUNT = "Rp-"


def _to_decimal(amount: object) -> Decimal | None:
    if amount is None or isinstance(amount, bool):
        return None
    if isinstance(amount, Decimal):
        value = amount
    elif isinstance(amount, int):
        value = Decimal(amount)
    elif isinstance(amount, float):
        # Via str() so binary float noise never enters the display value.
        try:
            value = Decimal(str(amount))
        except InvalidOperation:
            return None
    elif isinstance(amount, str):
        text = amount.strip()
        if not text:
            return None
        try:
            value = Decimal(text)
        except InvalidOperation:
            return None
    else:
        return None
    if not value.is_finite():
        return None
    return value


def format_idr(amount: object) -> str:
    """Format an amount as Indonesian Rupiah for Telegram display."""
    value = _to_decimal(amount)
    if value is None:
        return MISSING_AMOUNT
    sign = "-" if value < 0 else ""
    magnitude = abs(value)
    whole = int(magnitude)
    fraction = magnitude - whole
    grouped = f"{whole:,}".replace(",", ".")
    if fraction:
        sen = int((fraction * 100).to_integral_value())
        if sen == 100:  # e.g. 0.999 rounds up into the whole part
            grouped = f"{whole + 1:,}".replace(",", ".")
            sen = 0
        if sen:
            return f"{sign}Rp{grouped},{sen:02d}"
    return f"{sign}Rp{grouped}"


def format_usd_cents(amount: object) -> str:
    """Format USD minor units (cents) as ``$49.99``; never converted."""
    value = _to_decimal(amount)
    if value is None:
        return "$-"
    sign = "-" if value < 0 else ""
    cents = int(abs(value))
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def format_money(amount: object, currency: object = "IDR") -> str:
    if str(currency or "IDR").upper() == "USD":
        return format_usd_cents(amount)
    return format_idr(amount)
