"""The envelope: limits every remedy must satisfy, enforced in code (SPEC 6 step 5).

A remedy is never negative, never for a month outside the household's restoration window, and
never more than the reference engine's amount minus what was issued. Anything else is refused
here, whatever asked for it. This module has no way to lower a benefit or create a debt: the only
action it can approve is paying a household more.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MONTH_RULE = "REG-273.17-b"  # discovery or notification: counted in months
DATE_RULE = "REG-273.17-a-1"  # a restoration request or fair hearing: counted from the date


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
    issuance_date: str = ""


@cache
def restoration_months() -> int:
    """The 12-month limit, read from lookback/restoration.json and checked against its quote."""
    entry = json.loads((ROOT / "lookback" / "restoration.json").read_text("utf-8"))["months"]
    registry = yaml.safe_load((ROOT / "regs" / "registry.yaml").read_text("utf-8"))
    text = next(e["text"] for e in registry["entries"] if e["id"] == entry["excerpt_id"])
    if entry["quote"] not in text or f"{entry['value']} months" not in entry["quote"]:
        raise ValueError("lookback/restoration.json does not quote its registry excerpt")
    months: int = entry["value"]
    return months


def months_before(day: str, months: int) -> str:
    """The same day `months` earlier (clamped to the month's last day), as YYYY-MM-DD."""
    date = dt.date.fromisoformat(day)
    index = date.year * 12 + date.month - 1 - months
    year, month = divmod(index, 12)
    month += 1
    last = (dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(year, month, min(date.day, last)).isoformat()


@dataclass(frozen=True)
class Window:
    """One household's restoration window (SPEC 6 step 3).

    MONTH_RULE (7 CFR 273.17(b)): the anchor month and the `months` before it qualify.
    DATE_RULE (7 CFR 273.17(a)(1)): an issuance qualifies unless its date is more than `months`
    before the anchor date.
    """

    anchor_date: str
    rule: str
    months: int

    def admits(self, month: str, issuance_date: str) -> bool:
        if self.rule == MONTH_RULE:
            return month in discovery_window(self.anchor_date[:7], self.months)
        if self.rule == DATE_RULE:
            return issuance_date >= months_before(self.anchor_date, self.months)
        raise ValueError(f"unknown window rule {self.rule}")

    def describe(self) -> dict[str, object]:
        return {"anchor_date": self.anchor_date, "rule": self.rule, "months": self.months}


def check(remedy: Remedy, window: Window | frozenset[str]) -> Remedy:
    """Return the remedy unchanged if it is inside the envelope; raise otherwise."""
    if remedy.remedy_cents <= 0:
        raise OutsideEnvelope(f"{remedy.record_id}: remedy must be positive")
    inside = (
        window.admits(remedy.month, remedy.issuance_date or f"{remedy.month}-01")
        if isinstance(window, Window)
        else remedy.month in window
    )
    if not inside:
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
