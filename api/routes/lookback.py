"""Published lookback runs, read-only: "Who else" and the caseworker queue (SPEC 3.3 story 4).

Everything here is read from `evidence/runs/<appeal>/`, the files a lookback run publishes. The
API recomputes the household, row and cent totals from the remedies CSV and checks them, and the
CSV's sha256, against `lookback.json`; both checks are returned with every answer so a page can
never show totals that disagree with the run without saying so. There are no write routes: a
remedy is a proposal for a person to approve, and an over-payment is never acted on here.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path as FsPath
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path, Query

router = APIRouter()

RUNS = FsPath(__file__).resolve().parents[2] / "evidence" / "runs"
APPEAL = Annotated[str, Path(pattern=r"^A-\d{3}$", description="Appeal id, for example A-001")]
QUEUE_ACTION = (
    "No action is available here. Recount never lowers a benefit or creates a debt: "
    "a person reviews each case and decides."
)


@dataclass(frozen=True)
class Published:
    summary: dict[str, Any]
    households: list[dict[str, Any]]
    checks: dict[str, bool]
    overpaid: list[dict[str, Any]]
    inconclusive: list[dict[str, Any]]
    error: str | None = None
    queue_error: str | None = None
    disagreements: list[dict[str, Any]] = field(default_factory=list)
    verification: list[dict[str, Any]] = field(default_factory=list)
    run: str = ""  # sha256 of lookback.json: answers from different runs never mix


def _folder(appeal: str) -> FsPath:
    folder = RUNS / appeal
    if not (folder / "lookback.json").is_file():
        raise HTTPException(status_code=404, detail=f"no published lookback for {appeal}")
    return folder


def _stamp(folder: FsPath) -> tuple[tuple[str, int, int, int, int], ...]:
    """Name, inode, size, mtime and ctime of every file: a replaced or rewritten file always
    changes one of them (ctime moves on any write, even when mtime is set back)."""
    stamps = []
    for path in sorted(folder.iterdir()):
        if path.is_file():
            st = path.stat()
            stamps.append((path.name, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
    return tuple(stamps)


def published(appeal: str) -> Published:
    folder = _folder(appeal)
    return load(str(folder), _stamp(folder))


class DamagedRun(ValueError):
    """A published file cannot be read as the run wrote it."""


# What the pages read from lookback.json: a summary without these is damaged, not shown.
SUMMARY_FIELDS: dict[str, type] = {
    "window": list, "classes": dict, "appellant": dict, "other_households": dict,
    "ledger_head": dict, "determinations": int, "units": int, "caseworker_queue_rows": int,
    "adverse_actions": int, "envelope_refusals": int,
}  # fmt: skip
SUMMARY_COUNTS = {
    "appellant": ("remedy_rows", "remedy_total_cents"),
    "other_households": ("households_underpaid", "remedy_rows", "remedy_total_cents"),
    "ledger_head": ("seq",),
}


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _shape_error(summary: dict[str, Any]) -> str | None:
    for name, kind in SUMMARY_FIELDS.items():
        value = summary.get(name)
        if not isinstance(value, kind) or isinstance(value, bool):
            return f"{name} is missing or not {kind.__name__}"
    for section, names in SUMMARY_COUNTS.items():
        for name in names:
            if not _is_int(summary[section].get(name)):
                return f"{section}.{name} is not an integer"
    if not all(isinstance(month, str) for month in summary["window"]):
        return "window is not a list of months"
    if not isinstance(summary["ledger_head"].get("hash"), str):
        return "ledger_head.hash is not a string"
    return None


def _households(data: bytes, appeal: str) -> list[dict[str, Any]]:
    try:
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
        return _aggregate(rows, appeal)
    except (UnicodeDecodeError, csv.Error, KeyError, TypeError, ValueError) as exc:
        raise DamagedRun(f"the remedies file cannot be read: {type(exc).__name__}") from exc


@lru_cache(maxsize=8)
def load(folder_name: str, stamp: tuple[tuple[str, int, int, int, int], ...]) -> Published:
    """Read and check one published run; cached until any of its files changes.

    A damaged remedies file is reported through failed checks and an `error`, never a crash.
    """
    folder = FsPath(folder_name)
    appeal = folder.name
    try:
        raw = (folder / "lookback.json").read_bytes()
        summary: dict[str, Any] = json.loads(raw.decode("utf-8"))
        if not isinstance(summary, dict):
            raise ValueError("lookback.json is not an object")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=f"{appeal}: lookback.json is damaged") from exc
    if why := _shape_error(summary):
        raise HTTPException(status_code=500, detail=f"{appeal}: lookback.json is damaged: {why}")
    remedies = folder / f"remedies-{appeal}.csv"
    error = None
    try:
        data = remedies.read_bytes() if remedies.is_file() else b""
    except OSError as exc:
        data, error = b"", f"the remedies file cannot be read: {type(exc).__name__}"
    try:
        households = _households(data, appeal) if error is None else []
    except DamagedRun as exc:
        households, error = [], str(exc)
    checked = _checked(summary, households, data, folder, error)
    return replace(checked, run=hashlib.sha256(raw).hexdigest())


def _aggregate(rows: list[dict[str, str]], appeal: str) -> list[dict[str, Any]]:
    by_unit: dict[str, dict[str, Any]] = {}
    for row in rows:
        unit = by_unit.setdefault(row["unit_id"], {
            "unit_id": row["unit_id"], "appellant": row["unit_id"] == appeal,
            "months": [], "remedy_cents": 0,
        })  # fmt: skip
        remedy = int(row["remedy_cents"])
        unit["months"].append({
            "month": row["month"], "issued_cents": int(row["issued_cents"]),
            "correct_cents": int(row["correct_cents"]), "remedy_cents": remedy,
        })  # fmt: skip
        unit["remedy_cents"] += remedy
    households = sorted(by_unit.values(), key=lambda u: (-u["remedy_cents"], u["unit_id"]))
    for unit in households:
        unit["months"].sort(key=lambda m: m["month"])
    return households


def _section(summary: dict[str, Any], name: str) -> dict[str, Any]:
    value = summary.get(name)
    return value if isinstance(value, dict) else {}


REVIEW_FILES = ("caseworker-queue.json", "inconclusive.json", "disagreements.json")


def _checked(
    summary: dict[str, Any],
    households: list[dict[str, Any]],
    data: bytes,
    folder: FsPath,
    error: str | None,
) -> Published:
    """Compare everything read with what the run recorded; a malformed summary fails, never
    crashes."""
    own = [u for u in households if u["appellant"]]
    others = [u for u in households if not u["appellant"]]

    def totals(units: list[dict[str, Any]]) -> tuple[int, int]:
        return sum(len(u["months"]) for u in units), sum(u["remedy_cents"] for u in units)

    expected_others = _section(summary, "other_households")
    expected_own = _section(summary, "appellant")
    totals_ok = (
        len(households) == summary.get("households_underpaid")
        and totals(households) == (summary.get("remedy_rows"), summary.get("remedy_total_cents"))
        and len(others) == expected_others.get("households_underpaid")
        and totals(others)
        == (expected_others.get("remedy_rows"), expected_others.get("remedy_total_cents"))
        and totals(own) == (expected_own.get("remedy_rows"), expected_own.get("remedy_total_cents"))
    )
    checks = {
        "remedies_csv_sha256": hashlib.sha256(data).hexdigest()
        == summary.get("remedies_csv_sha256"),
        "totals_equal_summary": bool(totals_ok) and error is None,
    }

    # The human-review files must be byte for byte what the run hashed into its ledger.
    queue_errors: list[str] = []
    recorded = _section(summary, "review_files_sha256")
    if not recorded:
        queue_errors.append("the run does not record hashes for its review files")

    def listed(name: str) -> list[dict[str, Any]]:
        """A missing, damaged or changed review file is an error, never an empty queue."""
        path = folder / name
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            queue_errors.append(f"{name} is missing")
            return []
        except OSError:  # a directory or an unreadable file: this run's queue, not the others
            queue_errors.append(f"{name} cannot be read")
            return []
        if recorded and hashlib.sha256(raw).hexdigest() != recorded.get(name):
            queue_errors.append(f"{name} does not match the sha256 the run recorded")
        try:
            items = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            queue_errors.append(f"{name} is damaged")
            return []
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            queue_errors.append(f"{name} is not a list of cases")
            return []
        return items

    overpaid, inconclusive, disagreements = (listed(name) for name in REVIEW_FILES)
    if not all(isinstance(c.get(k), dict) for c in disagreements for k in ("fixed", "reference")):
        queue_errors.append("disagreements.json has a case without both engine outcomes")
    # Runs since T-038 also list households paid more only if a person verifies their costs.
    has_verification = "verification_queue_rows" in summary
    verification = listed("needs-verification.json") if has_verification else []
    classes = _section(summary, "classes")
    counts = {
        "over-paid": (len(overpaid), summary.get("caseworker_queue_rows")),
        "inconclusive": (len(inconclusive), classes.get("INCONCLUSIVE", 0)),
        "disagreement": (len(disagreements), summary.get("disagreement_rows")),
    }
    if has_verification:
        counts["verification"] = (len(verification), summary.get("verification_queue_rows"))
    for label, (found, expected) in counts.items():
        if found != expected:
            queue_errors.append(f"{label} cases do not match the run's count")
    return Published(
        summary,
        households,
        checks,
        overpaid,
        inconclusive,
        error,
        "; ".join(dict.fromkeys(queue_errors)) or None,
        disagreements,
        verification,
    )


@router.get("/api/lookbacks", summary="Published lookback runs")
def list_lookbacks() -> list[dict[str, Any]]:
    if not RUNS.is_dir():
        return []
    appeals = sorted(p.parent.name for p in RUNS.glob("A-[0-9][0-9][0-9]/lookback.json"))
    runs: list[dict[str, Any]] = []
    for appeal in appeals:
        try:
            runs.append({**published(appeal).summary, "appeal": appeal})  # the folder decides
        except HTTPException as exc:  # one damaged run must not hide the others
            runs.append({"appeal": appeal, "error": str(exc.detail)})
    return runs


@router.get("/api/lookbacks/{appeal}", summary="One lookback: its summary and integrity checks")
def get_lookback(appeal: APPEAL) -> dict[str, Any]:
    run = published(appeal)
    return {"summary": run.summary, "checks": run.checks, "error": run.error, "run": run.run}


@router.get(
    "/api/lookbacks/{appeal}/households",
    summary="Households the bug under-paid, with each month's remedy",
)
def get_households(
    appeal: APPEAL,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    run = published(appeal)
    return {
        "total": len(run.households),
        "offset": offset,
        "limit": limit,
        "items": run.households[offset : offset + limit],
        "checks": run.checks,
        "error": run.error,
        "run": run.run,
    }


@router.get(
    "/api/lookbacks/{appeal}/queue",
    summary="Caseworker queue: over-paid, inconclusive and disputed cases, listed with no action",
)
def get_queue(appeal: APPEAL) -> dict[str, Any]:
    run = published(appeal)
    return {
        "overpaid": run.overpaid,
        "inconclusive": run.inconclusive,
        "disagreements": run.disagreements,
        "needs_verification": run.verification,
        "action": QUEUE_ACTION,
        "error": run.queue_error,
    }
