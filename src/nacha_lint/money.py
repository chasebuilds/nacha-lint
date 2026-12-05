"""Money as integer cents. Parsing goes through Decimal; float never touches an amount."""

from decimal import Decimal, InvalidOperation


class MoneyError(ValueError):
    pass


def parse_dollars(text: str) -> int:
    """'1,234.56' or '$12' -> cents. Rejects negatives and sub-cent precision."""
    cleaned = text.strip().replace(",", "").removeprefix("$").strip()
    if not cleaned:
        raise MoneyError("empty amount")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise MoneyError(f"not a number: {text!r}") from None
    if not value.is_finite():
        raise MoneyError(f"not a finite amount: {text!r}")
    if value < 0:
        raise MoneyError(f"negative amount: {text!r}")
    cents = value * 100
    if cents != cents.to_integral_value():
        raise MoneyError(f"more than 2 decimal places: {text!r}")
    return int(cents)


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"
