"""Parse printed dollar amounts into integer cents without ever using floats."""

from __future__ import annotations

import re

_DOLLARS = re.compile(r"^\$?(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{2}))?$")


def dollars_to_cents(text: str) -> int:
    """'$1,330' -> 133000, '$205.66' -> 20566. Raises ValueError on anything else."""
    match = _DOLLARS.match(text.strip())
    if not match:
        raise ValueError(f"not a dollar amount: {text!r}")
    whole = int(match.group(1).replace(",", ""))
    cents = int(match.group(2) or "0")
    return whole * 100 + cents
