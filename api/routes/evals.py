"""The eval results behind every number Recount quotes, served as committed (SPEC 3.3 story 6).

Each file in `evals/results/` is returned whole, with its sha256, so the reliability page can
show the numbers and anyone can check them against the repository. Nothing here computes or
edits a result: `make eval` writes them.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from fastapi.responses import Response

router = APIRouter()

EVALS = Path(__file__).resolve().parents[2] / "evals"
RESULTS = EVALS / "results"
# One rule for the names that are listed and the names that can be downloaded.
NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*\.json$"
RESULT_NAME = Annotated[str, PathParam(pattern=NAME_PATTERN)]


def _result_files() -> list[Path]:
    if not RESULTS.is_dir():
        return []
    return sorted(p for p in RESULTS.iterdir() if p.is_file() and re.match(NAME_PATTERN, p.name))


def _read(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    entry: dict[str, Any] = {
        "file": f"evals/results/{path.name}",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "result": None,
        "error": None,
    }
    try:
        entry["result"] = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        entry["error"] = f"not valid JSON: {exc}"  # shown, never silently dropped
    return entry


@router.get("/api/evals", summary="Every eval result file, as committed, with its sha256")
def list_evals() -> dict[str, Any]:
    files = _result_files()
    baseline_path = EVALS / "baseline.json"
    baseline = json.loads(baseline_path.read_text("utf-8")) if baseline_path.is_file() else None
    return {"results": [_read(path) for path in files], "baseline": baseline}


@router.get("/api/evals/negative-results", summary="What the engine does not reproduce")
def negative_results() -> dict[str, str]:
    path = EVALS / "NEGATIVE_RESULTS.md"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="evals/NEGATIVE_RESULTS.md is missing")
    return {"file": "evals/NEGATIVE_RESULTS.md", "markdown": path.read_text("utf-8")}


@router.get(
    "/api/evals/files/{name}",
    summary="One result file's exact committed bytes",
    response_class=Response,
)
def result_file(name: RESULT_NAME) -> Response:
    path = RESULTS / name
    if path not in _result_files():
        raise HTTPException(status_code=404, detail=f"evals/results/{name} does not exist")
    return Response(content=path.read_bytes(), media_type="application/json")
