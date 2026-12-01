from __future__ import annotations

from importlib.metadata import version

from fastapi import APIRouter
from pydantic import BaseModel
from recount_engine.explain import registry
from recount_engine.params import PARAMS_DIR

router = APIRouter()


class Health(BaseModel):
    status: str
    engine_version: str
    fiscal_years: list[int]
    registry_entries: int


@router.get("/api/health", response_model=Health, summary="Service health and loaded data")
def health() -> Health:
    years = sorted(int(p.stem[2:]) for p in PARAMS_DIR.glob("fy*.json") if p.stem[2:].isdigit())
    return Health(
        status="ok",
        engine_version=version("recount-engine"),
        fiscal_years=years,
        registry_entries=len(registry()),
    )
