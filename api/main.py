"""FastAPI application: the engine over HTTP, plus the built web UI when present."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api.routes import ask, calc, evals, health, lookback

WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"

app = FastAPI(
    title="Recount API",
    summary="SNAP allotments in integer cents with a line-by-line, cited explanation.",
    description=(
        "Recount is not an eligibility determination system and not legal advice. "
        "It never reduces a benefit, creates a debt or closes a case."
    ),
    version="0.1.0",
)
app.include_router(health.router, tags=["health"])
app.include_router(calc.router, tags=["calculate"])
app.include_router(ask.router, tags=["ask"])
app.include_router(lookback.router, tags=["lookback"])
app.include_router(evals.router, tags=["evals"])

if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
