"""The reliability API serves evals/results exactly as committed, read-only."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.routes import evals

ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)


def test_every_result_file_is_served_byte_for_byte() -> None:
    body = client.get("/api/evals").json()
    files = sorted((ROOT / "evals" / "results").glob("*.json"))
    assert [r["file"] for r in body["results"]] == [f"evals/results/{f.name}" for f in files]
    for served, path in zip(body["results"], files, strict=True):
        raw = path.read_bytes()
        assert served["sha256"] == hashlib.sha256(raw).hexdigest()
        assert served["result"] == json.loads(raw)


def test_targets_and_baseline_come_with_the_results() -> None:
    body = client.get("/api/evals").json()
    assert body["baseline"] == json.loads((ROOT / "evals" / "baseline.json").read_text("utf-8"))


def test_negative_results_are_served_as_written() -> None:
    response = client.get("/api/evals/negative-results")
    assert response.status_code == 200
    text = (ROOT / "evals" / "NEGATIVE_RESULTS.md").read_text("utf-8")
    assert response.json() == {"file": "evals/NEGATIVE_RESULTS.md", "markdown": text}


def test_a_damaged_result_is_reported_not_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = tmp_path / "results"
    results.mkdir()
    (results / "e1.json").write_text('{"eval": "E1"}', "utf-8")
    (results / "e9.json").write_text("{broken", "utf-8")
    monkeypatch.setattr(evals, "RESULTS", results)
    body = client.get("/api/evals").json()
    assert [r["file"] for r in body["results"]] == [
        "evals/results/e1.json",
        "evals/results/e9.json",
    ]
    assert body["results"][1]["result"] is None and "not valid JSON" in body["results"][1]["error"]


def test_the_evals_routes_only_read() -> None:
    paths = app.openapi()["paths"]
    for path, operations in paths.items():
        if path.startswith("/api/evals"):
            assert set(operations) == {"get"}, path


def test_each_result_file_is_downloadable_byte_for_byte() -> None:
    for path in sorted((ROOT / "evals" / "results").glob("*.json")):
        response = client.get(f"/api/evals/files/{path.name}")
        assert response.status_code == 200
        assert response.content == path.read_bytes()
        assert response.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("name", ["../baseline.json", "e1.txt", "E1.JSON", "missing.json"])
def test_only_result_files_can_be_downloaded(name: str) -> None:
    assert client.get(f"/api/evals/files/{name}").status_code in (404, 422)


def test_every_listed_result_has_a_working_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = tmp_path / "results"
    results.mkdir()
    for name in ("e1.json", "E2-oracle.json", "e3.v2.json"):
        (results / name).write_text("{}", "utf-8")
    (results / "notes.txt").write_text("x", "utf-8")
    monkeypatch.setattr(evals, "RESULTS", results)
    listed = [r["file"].split("/")[-1] for r in client.get("/api/evals").json()["results"]]
    assert listed == ["E2-oracle.json", "e1.json", "e3.v2.json"]
    for name in listed:
        assert client.get(f"/api/evals/files/{name}").content == b"{}"
