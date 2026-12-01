"""Fiscal-year parameters, read from engine/params/fy<YEAR>.json. Nothing here is hard-coded."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from recount_engine.household import AllotmentArea


def first_existing(*candidates: Path) -> Path:
    return next((path for path in candidates if path.exists()), candidates[-1])


# Installed wheel: recount_engine/data/params. Source checkout: engine/params.
PARAMS_DIR = first_existing(
    Path(__file__).resolve().parent / "data" / "params",
    Path(__file__).resolve().parents[1] / "params",
)

# Income limits and deductions are printed per area; Alaska's three allotment areas share one.
DEDUCTION_AREA: dict[AllotmentArea, str] = {
    "contiguous": "contiguous",
    "guam": "guam",
    "virgin_islands": "virgin_islands",
    "alaska_urban": "alaska",
    "alaska_rural_1": "alaska",
    "alaska_rural_2": "alaska",
    "hawaii": "hawaii",
}


class MissingParameters(LookupError):
    """No parameter file exists for the requested fiscal year."""


@dataclass(frozen=True)
class Lookup:
    """A parameter value and the path it was read from, for the explanation line."""

    cents: int
    path: str


@dataclass(frozen=True)
class Params:
    fiscal_year: int
    data: dict[str, Any]

    @property
    def name(self) -> str:
        return f"fy{self.fiscal_year}"

    def _by_size(self, table: dict[str, Any], size: int, path: str) -> Lookup:
        by_size: list[int] = table["by_size"]
        if size <= len(by_size):
            return Lookup(by_size[size - 1], f"{path}.by_size[{size}]")
        extra = size - len(by_size)
        cents = by_size[-1] + extra * int(table["each_additional"])
        return Lookup(cents, f"{path}.by_size[{len(by_size)}] + {extra} x each_additional")

    def income_limit(self, kind: str, area: AllotmentArea, size: int) -> Lookup:
        key = {"gross": "gross_130_percent", "net": "net_100_percent"}[kind]
        income_area = DEDUCTION_AREA[area]
        table = self.data["income_limits"][key]["areas"][income_area]
        return self._by_size(table, size, f"{self.name}.income_limits.{key}.{income_area}")

    def max_allotment(self, area: AllotmentArea, size: int) -> Lookup:
        table = self.data["max_allotment"][area]
        path = f"{self.name}.max_allotment.{area}"
        through = table["each_additional_through_size"]
        # A year whose table prints no large-household cap (FY2024) keeps adding the increment.
        if through is not None and size > int(through):
            return Lookup(int(table["size_18_and_over"]), f"{path}.size_18_and_over")
        return self._by_size(table, size, path)

    def minimum_benefit(self, area: AllotmentArea) -> tuple[Lookup, int]:
        table = self.data["minimum_benefit"]
        path = f"{self.name}.minimum_benefit.areas.{area}"
        return Lookup(int(table["areas"][area]), path), int(table["max_unit_size"])

    def standard_deduction(self, area: AllotmentArea, size: int) -> Lookup:
        deduction_area = DEDUCTION_AREA[area]
        by_size: list[int] = self.data["standard_deduction"]["areas"][deduction_area]["by_size"]
        index = min(size, len(by_size))  # the last size listed applies to every larger household
        path = f"{self.name}.standard_deduction.{deduction_area}.by_size[{index}]"
        return Lookup(by_size[index - 1], path)

    def area_amount(self, table: str, area: AllotmentArea) -> Lookup:
        deduction_area = DEDUCTION_AREA[area]
        cents = int(self.data[table]["areas"][deduction_area])
        return Lookup(cents, f"{self.name}.{table}.{deduction_area}")

    def asset_limit(self, elderly_or_disabled: bool) -> Lookup:
        key = "elderly_or_disabled_member" if elderly_or_disabled else "general"
        return Lookup(int(self.data["asset_limits"][key]), f"{self.name}.asset_limits.{key}")


@cache
def load(fiscal_year: int, params_dir: Path = PARAMS_DIR) -> Params:
    path = params_dir / f"fy{fiscal_year}.json"
    if not path.is_file():
        raise MissingParameters(f"no parameter file for fiscal year {fiscal_year}: {path.name}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("fiscal_year") != fiscal_year:
        raise MissingParameters(f"{path.name} holds fiscal year {data.get('fiscal_year')}")
    return Params(fiscal_year, data)


@dataclass(frozen=True)
class Regulatory:
    """Numbers fixed by 7 CFR 273 itself, each tied to a registry excerpt (engine/params)."""

    earned_income_deduction_percent: int
    medical_deduction_threshold_cents: int
    shelter_income_share_percent: int
    net_income_contribution_percent: int


@cache
def regulatory(params_dir: Path = PARAMS_DIR) -> Regulatory:
    data = json.loads((params_dir / "regulatory.json").read_text(encoding="utf-8"))["values"]
    return Regulatory(**{name: int(entry["value"]) for name, entry in data.items()})
