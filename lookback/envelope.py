"""The envelope: limits every remedy must satisfy, enforced in code (SPEC 6 step 5).

A remedy is never negative, never for a month outside the household's restoration window, and
never more than the reference engine's amount minus what was issued. Anything else is refused
here, whatever asked for it. This module has no way to lower a benefit or create a debt: the only
action it can approve is paying a household more.
"""

from __future__ import annotations

from dataclasses import dataclass


class OutsideEnvelope(ValueError):
    """A proposed remedy breaks the envelope and must not be issued."""


@dataclass(frozen=True)
class Remedy:
    record_id: str
    unit_id: str
    month: str
    issued_cents: int
    correct_cents: int
    reference_cents: int
    remedy_cents: int
    issuance_ledger_seq: int


def check(remedy: Remedy, window: frozenset[str]) -> Remedy:
    """Return the remedy unchanged if it is inside the envelope; raise otherwise."""
    if remedy.remedy_cents <= 0:
        raise OutsideEnvelope(f"{remedy.record_id}: remedy must be positive")
    if remedy.month not in window:
        raise OutsideEnvelope(f"{remedy.record_id}: {remedy.month} is outside the window")
    if remedy.remedy_cents > remedy.reference_cents - remedy.issued_cents:
        raise OutsideEnvelope(f"{remedy.record_id}: remedy exceeds the reference amount")
    if remedy.remedy_cents != remedy.correct_cents - remedy.issued_cents:
        raise OutsideEnvelope(f"{remedy.record_id}: remedy is not correct minus issued")
    return remedy


def discovery_window(anchor_month: str, months: int = 12) -> frozenset[str]:
    """7 CFR 273.17(b): lost more than `months` before the month of discovery is not restored,
    so the anchor month and the `months` before it qualify."""
    year, month = (int(part) for part in anchor_month.split("-"))
    window = set()
    for back in range(months + 1):
        y, m = divmod((year * 12 + month - 1) - back, 12)
        window.add(f"{y}-{m + 1:02d}")
    return frozenset(window)
