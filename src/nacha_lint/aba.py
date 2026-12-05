"""ABA routing number check digit (weights 3, 7, 1 repeating, modulus 10)."""

WEIGHTS = (3, 7, 1, 3, 7, 1, 3, 7)
DIGITS = frozenset("0123456789")


def is_digits(text: str) -> bool:
    """True when text is non-empty and only ASCII 0-9 (str.isdigit accepts other scripts)."""
    return bool(text) and all(c in DIGITS for c in text)


def weighted_sum(prefix8: str) -> int:
    if len(prefix8) != 8 or not is_digits(prefix8):
        raise ValueError(f"expected 8 ASCII digits, got {prefix8!r}")
    return sum(int(d) * w for d, w in zip(prefix8, WEIGHTS, strict=True))


def check_digit(prefix8: str) -> int:
    """Check digit for the first 8 digits: next multiple of 10 minus the weighted sum."""
    return (10 - weighted_sum(prefix8) % 10) % 10


def with_check_digit(prefix8: str) -> str:
    return f"{prefix8}{check_digit(prefix8)}"


def is_valid_routing(routing: str) -> bool:
    if len(routing) != 9 or not is_digits(routing):
        return False
    return check_digit(routing[:8]) == int(routing[8])
