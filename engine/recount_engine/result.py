"""The output: status, allotment and the cited explanation lines."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from recount_engine.rules import Kind


class Status(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"
    INCONCLUSIVE = "INCONCLUSIVE"


class Line(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    kind: Kind
    amount_cents: int
    rule: str
    excerpt_id: str
    excerpt: str
    param: str | None = None
    rounding: str | None = None
    note: str | None = None


class Result(BaseModel):
    model_config = ConfigDict(frozen=True)

    fiscal_year: int
    unit_size: int
    area: str
    status: Status
    allotment_cents: int | None
    lines: list[Line]
    inconclusive_reasons: list[str]
    ineligible_reasons: list[str]
    options: dict[str, str | None]
    # 7 CFR 273.9(d)(6)(i): set only for a homeless household taking the homeless shelter
    # deduction whose shelter costs are not verified but would give a higher allotment if they
    # were. That allotment, for a person to follow up; it is never paid without verification.
    if_costs_verified_allotment_cents: int | None = None
