"""The eval results behind every number Recount quotes, served as committed (SPEC 3.3 story 6).

Each file in `evals/results/` is returned whole, with its sha256, so the reliability page can
show the numbers and anyone can check them against the repository. Nothing here computes or
edits a result: `make eval` writes them.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

router = APIRouter()

EVALS = Path(__file__).resolve().parents[2] / "evals"
RESULTS = EVALS / "results"


def _result_files() -> list[Path]:
    """Every `*.json` entry in evals/results, whatever its name: none is dropped unreported."""
    if not RESULTS.is_dir():
        return []
    return sorted(
        p for p in RESULTS.iterdir() if p.name.endswith(".json") and (p.is_symlink() or p.is_file())
    )


def _display(name: str) -> str:
    """The name as printable text: a refused name has its undecodable bytes and controls escaped."""
    return name if _name_refused(name) is None else name.encode("unicode_escape").decode("ascii")


def _name_refused(name: str) -> str | None:
    """Why a result's name gets no download link, or None when it can be served as is."""
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return "the file name is not valid UTF-8, so no link is offered"
    if any(unicodedata.category(c).startswith("C") for c in name):
        return "the file name has a control or non-printing character, so no link is offered"
    return None


def _parse(raw: bytes) -> Any:
    """Strict JSON: NaN, Infinity and lone surrogates are faults, never a failed response."""

    def reject(token: str) -> None:
        raise ValueError(f"{token} is not allowed")

    value = json.loads(raw.decode("utf-8"), parse_constant=reject)
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return value


def _read(path: Path) -> dict[str, Any]:
    refused = _name_refused(path.name)
    entry: dict[str, Any] = {
        "file": f"evals/results/{_display(path.name)}",
        "sha256": None,
        "result": None,
        "error": None,
        "download": None if refused else f"/api/evals/files/{quote(path.name, safe='')}",
        "download_refused": refused,
    }
    if path.is_symlink():
        entry["error"] = "a symbolic link, not a committed file: not read"
        entry["download"], entry["download_refused"] = None, "a symbolic link is never served"
        return entry
    try:
        raw = path.read_bytes()
    except OSError as exc:
        entry["error"] = f"could not be read: {exc.strerror}"  # shown, never silently dropped
        return entry
    entry["sha256"] = hashlib.sha256(raw).hexdigest()
    try:
        entry["result"] = _parse(raw)
    except (ValueError, RecursionError) as exc:
        entry["error"] = f"not valid JSON: {exc}"  # shown, never silently dropped
    return entry


def _baseline() -> tuple[dict[str, Any] | None, str | None]:
    """The regression floors, or why they cannot be shown; a fault never hides the results."""
    path = EVALS / "baseline.json"
    if not path.is_file():
        return None, "evals/baseline.json is missing"
    try:
        value = _parse(path.read_bytes())
    except OSError as exc:
        return None, f"evals/baseline.json could not be read: {exc.strerror}"
    except (ValueError, RecursionError) as exc:
        return None, f"evals/baseline.json: not valid JSON: {exc}"
    if not isinstance(value, dict):
        return None, "evals/baseline.json is not a JSON object"
    return value, None


@router.get("/api/evals", summary="Every eval result file, as committed, with its sha256")
def list_evals() -> dict[str, Any]:
    baseline, baseline_error = _baseline()
    return {
        "results": [_read(path) for path in _result_files()],
        "baseline": baseline,
        "baseline_error": baseline_error,
    }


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
def result_file(name: str) -> Response:
    # Only a name taken from the listing itself is served: nothing is joined from the request,
    # so no request can reach outside evals/results.
    served = {
        p.name: p for p in _result_files() if not p.is_symlink() and _name_refused(p.name) is None
    }
    path = served.get(name)
    if path is None:
        raise HTTPException(status_code=404, detail=f"evals/results/{_display(name)} is not served")
    return Response(content=path.read_bytes(), media_type="application/json")
