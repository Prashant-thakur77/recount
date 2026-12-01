from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from recount_engine import Household, Options, Result, calculate

from api.fixtures import ALIASES, fixture, golden_cases

router = APIRouter()


class CalcRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household: Household
    options: Options = Options()


@router.post(
    "/api/calc",
    response_model=Result,
    summary="Calculate one household's allotment with a cited explanation",
)
def calc(request: CalcRequest) -> Result:
    return calculate(request.household, request.options)


class Fixture(BaseModel):
    id: str
    title: str
    household: Household
    options: Options


@router.get("/api/demo/fixtures", response_model=list[Fixture], summary="Demo households")
def fixtures() -> list[Fixture]:
    names = {target: alias for alias, target in ALIASES.items()}
    return [
        Fixture(
            id=names.get(case_id, case_id),
            title=case["title"],
            household=Household(**case["household"]),
            options=Options(**case.get("options", {})),
        )
        for case_id, case in golden_cases().items()
    ]


@router.get(
    "/api/demo/allotment",
    response_model=Result,
    summary="Calculate a named demo household (used by the synthetic monitor)",
    responses={404: {"description": "Unknown fixture"}},
)
def demo_allotment(
    fixture_id: str = Query(alias="fixture", examples=["cbpp-3person-fy2027"]),
) -> Result:
    case = fixture(fixture_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"unknown fixture {fixture_id!r}")
    return calculate(Household(**case["household"]), Options(**case.get("options", {})))
