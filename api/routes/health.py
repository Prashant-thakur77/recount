from __future__ import annotations

from importlib.metadata import version
from typing import get_args

from fastapi import APIRouter
from pydantic import BaseModel
from recount_engine import Household, Status, calculate
from recount_engine.explain import registry
from recount_engine.household import AllotmentArea
from recount_engine.params import PARAMS_DIR

router = APIRouter()


class Health(BaseModel):
    status: str
    engine_version: str
    fiscal_years: list[int]
    unusable_fiscal_years: list[int]
    registry_entries: int


def _probes(fiscal_year: int) -> list[Household]:
    """Households that between them read every table the engine uses, in every allotment area.

    Size 1 reads the first row of each table and the minimum benefit; size 20 reads the
    increments and the large-household cap. One household has an elderly member, medical and
    shelter costs (the elderly asset limit, the medical and excess shelter deductions); the other
    has none and takes the homeless shelter deduction (the general asset limit, the gross income
    test and the homeless deduction). Both have known assets and income under every limit.
    """

    def probe(area: AllotmentArea, size: int, elderly: bool) -> Household:
        return Household(
            fiscal_year=fiscal_year,
            area=area,
            unit_size=size,
            elderly_or_disabled_members=1 if elderly else 0,
            earned_income_cents=50_000,
            unearned_income_cents=20_000,
            medical_expenses_cents=10_000 if elderly else 0,
            shelter_costs_cents=60_000 if elderly else 0,
            homeless_shelter_deduction=not elderly,
            assets_cents=0,
            categorically_eligible=False,
        )

    return [
        probe(area, size, elderly)
        for area in get_args(AllotmentArea)
        for size in (1, 20)
        for elderly in (True, False)
    ]


def _usable(fiscal_year: int) -> bool:
    """The engine loads this year's file and settles every probe household from it."""
    try:
        return all(
            calculate(probe).status is not Status.INCONCLUSIVE for probe in _probes(fiscal_year)
        )
    except Exception:  # a malformed file fails as KeyError, TypeError, ValueError and the like
        return False


@router.get("/api/health", response_model=Health, summary="Service health and loaded data")
def health() -> Health:
    found = sorted(int(p.stem[2:]) for p in PARAMS_DIR.glob("fy*.json") if p.stem[2:].isdigit())
    usable = [year for year in found if _usable(year)]
    unusable = [year for year in found if year not in usable]
    return Health(
        status="ok" if usable and not unusable else "degraded",
        engine_version=version("recount-engine"),
        fiscal_years=usable,
        unusable_fiscal_years=unusable,
        registry_entries=len(registry()),
    )
