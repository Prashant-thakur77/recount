"""The read-only lookback API: totals equal the published run, nothing can be changed."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.routes import lookback

ROOT = Path(__file__).resolve().parents[2]
PUBLISHED = ROOT / "evidence" / "runs" / "A-001" / "lookback.json"
client = TestClient(app)


DISAGREEMENT = {
    "record": "U7/2024-02", "issued_cents": 100,
    "fixed": {"status": "ELIGIBLE", "allotment_cents": 200},
    "reference": {"status": "ELIGIBLE", "allotment_cents": 300},
}  # fmt: skip


def _write_run(folder: Path, rows: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = ["record_id", "unit_id", "month", "issued_cents", "correct_cents",
               "reference_cents", "remedy_cents", "issuance_ledger_seq"]  # fmt: skip
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row[c] for c in columns])
    data = buffer.getvalue().encode()
    folder.mkdir(parents=True)
    (folder / f"remedies-{folder.name}.csv").write_bytes(data)
    own = [r for r in rows if r["unit_id"] == folder.name]
    others = [r for r in rows if r["unit_id"] != folder.name]
    summary: dict[str, Any] = {
        "appeal": folder.name,
        "timeline": "simulated",
        "window": ["2024-03", "2024-04", "2024-05", "2024-06"],
        "determinations": 40,
        "units": 10,
        "envelope_refusals": 0,
        "ledger_head": {"seq": 12, "hash": "0" * 64},
        "households_underpaid": len({r["unit_id"] for r in rows}),
        "remedy_rows": len(rows),
        "remedy_total_cents": sum(r["remedy_cents"] for r in rows),
        "appellant": {
            "remedy_rows": len(own), "remedy_total_cents": sum(r["remedy_cents"] for r in own),
        },
        "other_households": {
            "households_underpaid": len({r["unit_id"] for r in others}),
            "remedy_rows": len(others),
            "remedy_total_cents": sum(r["remedy_cents"] for r in others),
        },
        "remedies_csv_sha256": hashlib.sha256(data).hexdigest(),
        "adverse_actions": 0,
        "caseworker_queue_rows": 1,
        "disagreement_rows": 1,
        "classes": {"INCONCLUSIVE": 1},
    }  # fmt: skip
    review = {
        "caseworker-queue.json": [
            {"record": "U9/2024-03", "issued_cents": 300, "correct_cents": 200}
        ],
        "inconclusive.json": [{"record": "U8/2024-01", "reasons": ["assets unknown"]}],
        "disagreements.json": [DISAGREEMENT],
    }
    hashes = {}
    for name, items in review.items():
        raw = json.dumps(items).encode()
        (folder / name).write_bytes(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
    summary["review_files_sha256"] = hashes
    summary.update(overrides)
    (folder / "lookback.json").write_text(json.dumps(summary), "utf-8")
    return summary


def _row(unit: str, month: str, remedy: int) -> dict[str, Any]:
    return {"record_id": f"{unit}/{month}", "unit_id": unit, "month": month,
            "issued_cents": 1000, "correct_cents": 1000 + remedy,
            "reference_cents": 1000 + remedy, "remedy_cents": remedy,
            "issuance_ledger_seq": 1}  # fmt: skip


@pytest.fixture
def runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(lookback, "RUNS", tmp_path)
    rows = [
        _row("A-900", "2024-03", 100),
        _row("A-900", "2024-04", 100),
        _row("U1", "2024-03", 100),
        _row("U2", "2024-05", 300),
        _row("U2", "2024-06", 300),
    ]
    _write_run(tmp_path / "A-900", rows)
    return tmp_path


def test_lists_published_lookbacks(runs: Path) -> None:
    body = client.get("/api/lookbacks").json()
    assert [b["appeal"] for b in body] == ["A-900"]


def test_households_are_aggregated_and_checked(runs: Path) -> None:
    body = client.get("/api/lookbacks/A-900/households").json()
    assert body["checks"] == {"remedies_csv_sha256": True, "totals_equal_summary": True}
    assert body["total"] == 3
    first = body["items"][0]
    assert first["unit_id"] == "U2" and first["remedy_cents"] == 600
    assert [m["month"] for m in first["months"]] == ["2024-05", "2024-06"]
    appellant = next(i for i in body["items"] if i["unit_id"] == "A-900")
    assert appellant["appellant"] is True and appellant["remedy_cents"] == 200


def test_pagination(runs: Path) -> None:
    page = client.get("/api/lookbacks/A-900/households", params={"offset": 1, "limit": 1}).json()
    assert page["total"] == 3 and len(page["items"]) == 1 and page["offset"] == 1
    assert client.get("/api/lookbacks/A-900/households", params={"limit": 0}).status_code == 422


def test_an_edited_csv_fails_its_check(runs: Path) -> None:
    path = runs / "A-900" / "remedies-A-900.csv"
    path.write_text(path.read_text("utf-8").replace(",300,1", ",900,1", 1), "utf-8")
    lookback.load.cache_clear()
    checks = client.get("/api/lookbacks/A-900/households").json()["checks"]
    assert checks == {"remedies_csv_sha256": False, "totals_equal_summary": False}


def test_totals_that_disagree_with_the_summary_fail_their_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lookback, "RUNS", tmp_path)
    _write_run(tmp_path / "A-901", [_row("U1", "2024-03", 100)], remedy_total_cents=999)
    checks = client.get("/api/lookbacks/A-901").json()["checks"]
    assert checks["totals_equal_summary"] is False


def test_queue_is_read_only_and_lists_overpaid_and_inconclusive(runs: Path) -> None:
    body = client.get("/api/lookbacks/A-900/queue").json()
    assert body["overpaid"][0]["record"] == "U9/2024-03"
    assert body["inconclusive"][0]["reasons"] == ["assets unknown"]
    assert "person" in body["action"] and body["error"] is None


@pytest.mark.parametrize(
    ("name", "content", "why"),
    [
        ("caseworker-queue.json", None, "caseworker-queue.json is missing"),
        ("caseworker-queue.json", "{not json", "caseworker-queue.json is damaged"),
        ("inconclusive.json", '{"record": "x"}', "inconclusive.json is not a list of cases"),
        ("caseworker-queue.json", "[]", "caseworker-queue.json does not match the sha256"),
        (
            "inconclusive.json",
            '[{"record": "U8/2024-01", "reasons": ["changed"]}]',
            "inconclusive.json does not match the sha256",
        ),
    ],
)
def test_a_missing_or_damaged_queue_is_an_error_not_an_empty_queue(
    runs: Path, name: str, content: str | None, why: str
) -> None:
    path = runs / "A-900" / name
    if content is None:
        path.unlink()
    else:
        path.write_text(content, "utf-8")
    body = client.get("/api/lookbacks/A-900/queue").json()
    assert why in body["error"]


@pytest.mark.parametrize("appeal", ["../A-900", "A-900x", "a-900", "A-9000", "..%2FA-900", "A-999"])
def test_unknown_or_malformed_appeals_are_not_found(runs: Path, appeal: str) -> None:
    for suffix in ("", "/households", "/queue"):
        assert client.get(f"/api/lookbacks/{appeal}{suffix}").status_code in (404, 422)


def test_no_route_can_change_a_lookback_remedy_or_case() -> None:
    paths = app.openapi()["paths"]
    lookbacks = {path for path in paths if path.startswith("/api/lookbacks")}
    assert len(lookbacks) == 4
    for path in lookbacks:
        assert set(paths[path]) == {"get"}, path
    writers = {path for path, ops in paths.items() if set(ops) - {"get"}}
    # The calculator and Ask Recount (T-033) only compute; neither stores anything.
    assert writers == {"/api/calc", "/api/ask"}


@pytest.mark.skipif(not PUBLISHED.exists(), reason="no published A-001 run in this checkout")
def test_the_published_a001_run_passes_both_checks() -> None:
    summary = json.loads(PUBLISHED.read_text("utf-8"))
    body = client.get("/api/lookbacks/A-001").json()
    assert body["checks"] == {"remedies_csv_sha256": True, "totals_equal_summary": True}
    assert body["summary"]["other_households"] == summary["other_households"]
    households = client.get("/api/lookbacks/A-001/households", params={"limit": 200}).json()
    assert households["total"] == summary["households_underpaid"]


@pytest.mark.parametrize(
    "damage",
    [
        b"\xff\xfe not utf-8",
        b"record_id,unit_id\nA/1,A\n",  # missing columns
        b"record_id,unit_id,month,issued_cents,correct_cents,reference_cents,remedy_cents,"
        b"issuance_ledger_seq\nU1/2024-03,U1,2024-03,1000,x,1100,1.5,1\n",  # not integers
    ],
    ids=["bad-utf8", "missing-columns", "non-integer"],
)
def test_a_damaged_remedies_file_fails_its_checks_without_crashing(
    runs: Path, damage: bytes
) -> None:
    (runs / "A-900" / "remedies-A-900.csv").write_bytes(damage)
    body = client.get("/api/lookbacks/A-900/households").json()
    assert body["checks"] == {"remedies_csv_sha256": False, "totals_equal_summary": False}
    assert body["items"] == [] and "cannot be read" in body["error"]


def test_a_file_replaced_with_the_same_mtime_is_reloaded(runs: Path) -> None:
    import os

    path = runs / "A-900" / "remedies-A-900.csv"
    assert client.get("/api/lookbacks/A-900").json()["checks"]["remedies_csv_sha256"] is True
    before = path.stat()
    path.write_text(path.read_text("utf-8").replace(",300,1", ",301,1", 1), "utf-8")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))  # put the old mtime back
    assert client.get("/api/lookbacks/A-900").json()["checks"]["remedies_csv_sha256"] is False


def test_the_queue_lists_disagreements(runs: Path) -> None:
    body = client.get("/api/lookbacks/A-900/queue").json()
    assert body["disagreements"] == [DISAGREEMENT]
    assert body["error"] is None


def test_a_run_without_review_hashes_is_flagged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lookback, "RUNS", tmp_path)
    _write_run(tmp_path / "A-902", [_row("U1", "2024-03", 100)], review_files_sha256=None)
    assert "does not record hashes" in client.get("/api/lookbacks/A-902/queue").json()["error"]


@pytest.mark.parametrize(
    "damage", ['"not an object"', '{"other_households": null, "appellant": 3}', "{broken"]
)
def test_one_damaged_summary_does_not_hide_the_other_runs(runs: Path, damage: str) -> None:
    _write_run(runs / "A-903", [_row("U1", "2024-03", 100)])
    (runs / "A-903" / "lookback.json").write_text(damage, "utf-8")
    listed = client.get("/api/lookbacks").json()
    assert [r["appeal"] for r in listed] == ["A-900", "A-903"]
    good = client.get("/api/lookbacks/A-900").json()
    assert good["checks"] == {"remedies_csv_sha256": True, "totals_equal_summary": True}
    response = client.get("/api/lookbacks/A-903")
    assert response.status_code == 500 and "lookback.json is damaged" in listed[1]["error"]


@pytest.mark.parametrize(
    "damage",
    [
        {"other_households": None},
        {"classes": None},
        {"appellant": {"remedy_rows": "7", "remedy_total_cents": 700}},
        {"window": "2024-03"},
        {"window": [202403]},
        {"ledger_head": None},
        {"ledger_head": {"seq": 12}},
        {"determinations": None},
        {"adverse_actions": True},
    ],
    ids=lambda d: next(iter(d)),
)
def test_a_summary_the_pages_cannot_show_is_a_clear_error(
    runs: Path, damage: dict[str, Any]
) -> None:
    _write_run(runs / "A-903", [_row("U1", "2024-03", 100)], **damage)
    listed = client.get("/api/lookbacks").json()
    assert [r["appeal"] for r in listed] == ["A-900", "A-903"]
    assert "lookback.json is damaged" in listed[1]["error"]
    for suffix in ("", "/households", "/queue"):
        response = client.get(f"/api/lookbacks/A-903{suffix}")
        assert response.status_code == 500
        assert "lookback.json is damaged" in response.json()["detail"]


def test_an_unreadable_review_file_is_an_error_and_hides_no_run(runs: Path) -> None:
    path = runs / "A-900" / "caseworker-queue.json"
    path.unlink()
    path.mkdir()  # a path that exists but cannot be read as a file
    listed = client.get("/api/lookbacks").json()
    assert [r["appeal"] for r in listed] == ["A-900"] and "error" not in listed[0]
    body = client.get("/api/lookbacks/A-900/queue").json()
    assert "caseworker-queue.json cannot be read" in body["error"]


def test_both_answers_name_the_run_they_come_from(runs: Path) -> None:
    path = runs / "A-900" / "lookback.json"
    run = hashlib.sha256(path.read_bytes()).hexdigest()
    assert client.get("/api/lookbacks/A-900").json()["run"] == run
    assert client.get("/api/lookbacks/A-900/households").json()["run"] == run
    summary = json.loads(path.read_text("utf-8"))
    path.write_text(json.dumps({**summary, "seed": 7}), "utf-8")  # a new run, same totals
    assert client.get("/api/lookbacks/A-900/households").json()["run"] != run


@pytest.mark.parametrize(
    "case",
    [
        {"record": "U7/2024-02", "issued_cents": 100},
        {**DISAGREEMENT, "fixed": None},
        {**DISAGREEMENT, "reference": "ELIGIBLE"},
    ],
    ids=["no-outcomes", "fixed-null", "reference-not-object"],
)
def test_a_disagreement_without_both_outcomes_is_an_error(runs: Path, case: dict[str, Any]) -> None:
    folder = runs / "A-900"
    raw = json.dumps([case]).encode()
    (folder / "disagreements.json").write_bytes(raw)
    summary = json.loads((folder / "lookback.json").read_text("utf-8"))
    summary["review_files_sha256"]["disagreements.json"] = hashlib.sha256(raw).hexdigest()
    (folder / "lookback.json").write_text(json.dumps(summary), "utf-8")  # hash and count agree
    body = client.get("/api/lookbacks/A-900/queue").json()
    assert "disagreements.json" in body["error"] and "outcome" in body["error"]


def test_a_run_with_a_verification_list_serves_and_checks_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lookback, "RUNS", tmp_path)
    summary = _write_run(tmp_path / "A-904", [_row("U1", "2024-03", 100)])
    items = [{"record": "U5/2024-04", "issued_cents": 21200, "if_costs_verified_cents": 27200,
              "rule": "REG-273.9-d-6-i"}]  # fmt: skip
    raw = json.dumps(items).encode()
    (tmp_path / "A-904" / "needs-verification.json").write_bytes(raw)
    summary["review_files_sha256"]["needs-verification.json"] = hashlib.sha256(raw).hexdigest()
    summary["verification_queue_rows"] = 1
    (tmp_path / "A-904" / "lookback.json").write_text(json.dumps(summary), "utf-8")
    body = client.get("/api/lookbacks/A-904/queue").json()
    assert body["needs_verification"] == items and body["error"] is None
    summary["verification_queue_rows"] = 2
    (tmp_path / "A-904" / "lookback.json").write_text(json.dumps(summary), "utf-8")
    body = client.get("/api/lookbacks/A-904/queue").json()
    assert "verification cases do not match" in body["error"]
