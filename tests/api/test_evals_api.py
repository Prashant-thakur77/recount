"""The reliability API serves evals/results exactly as committed, read-only."""

from __future__ import annotations

import hashlib
import json
import os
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


def _results_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    evals_dir = tmp_path / "evals"
    results = evals_dir / "results"
    results.mkdir(parents=True)
    (results / "e1.json").write_text('{"eval": "E1"}', "utf-8")
    monkeypatch.setattr(evals, "EVALS", evals_dir)
    monkeypatch.setattr(evals, "RESULTS", results)
    return results


@pytest.mark.parametrize(
    ("baseline", "reason"),
    [
        (None, "evals/baseline.json is missing"),
        ("{broken", "not valid JSON"),
        ("[1]", "not a JSON object"),
    ],
)
def test_a_baseline_fault_is_reported_and_the_results_still_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, baseline: str | None, reason: str
) -> None:
    results = _results_dir(tmp_path, monkeypatch)
    if baseline is not None:
        (results.parent / "baseline.json").write_text(baseline, "utf-8")
    response = client.get("/api/evals")
    assert response.status_code == 200
    body = response.json()
    assert [r["result"] for r in body["results"]] == [{"eval": "E1"}]
    assert body["baseline"] is None
    assert reason in body["baseline_error"]


def test_a_good_baseline_has_no_error() -> None:
    assert client.get("/api/evals").json()["baseline_error"] is None


@pytest.mark.parametrize("text", ['{"rate": NaN}', '{"rate": Infinity}', '{"s": "\\udcff"}'])
def test_a_result_json_cannot_serve_is_reported_not_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    results = _results_dir(tmp_path, monkeypatch)
    (results / "e2.json").write_text(text, "utf-8")
    response = client.get("/api/evals")
    assert response.status_code == 200
    first, second = response.json()["results"]
    assert first["result"] == {"eval": "E1"} and first["error"] is None
    assert second["result"] is None and "not valid JSON" in second["error"]


@pytest.mark.parametrize(
    "name", ["e 1.json", "_draft.json", ".e1.json", "e1 (copy).json", "é.json"]
)
def test_a_result_with_an_unusual_name_is_listed_and_downloadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    results = _results_dir(tmp_path, monkeypatch)
    (results / name).write_bytes(b'{"eval": "E9"}')
    served = {r["file"]: r for r in client.get("/api/evals").json()["results"]}
    entry = served[f"evals/results/{name}"]
    assert entry["result"] == {"eval": "E9"} and entry["download_refused"] is None
    response = client.get(entry["download"])
    assert response.status_code == 200
    assert response.content == b'{"eval": "E9"}'


@pytest.mark.parametrize("raw_name", [b"e\n1.json", b"e\xff.json"])
def test_a_name_that_cannot_be_served_is_listed_as_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw_name: bytes
) -> None:
    results = _results_dir(tmp_path, monkeypatch)
    (Path(os.fsdecode(bytes(results))) / os.fsdecode(raw_name)).write_bytes(b'{"eval": "E9"}')
    response = client.get("/api/evals")
    assert response.status_code == 200
    first, second = sorted(
        response.json()["results"], key=lambda r: r["file"] != "evals/results/e1.json"
    )
    assert first["download"] == "/api/evals/files/e1.json"
    assert second["download"] is None and second["download_refused"]
    assert second["result"] == {"eval": "E9"}


def test_a_symlink_in_results_is_refused_and_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = _results_dir(tmp_path, monkeypatch)
    secret = tmp_path / "outside.json"
    secret.write_text('{"secret": 1}', "utf-8")
    (results / "link.json").symlink_to(secret)
    served = {r["file"]: r for r in client.get("/api/evals").json()["results"]}
    entry = served["evals/results/link.json"]
    assert entry["result"] is None and entry["sha256"] is None and entry["download"] is None
    assert "symbolic link" in entry["error"]
    assert client.get("/api/evals/files/link.json").status_code == 404


@pytest.mark.parametrize(
    "path",
    ["..%2Fbaseline.json", "%2E%2E%2Fbaseline.json", "..%5Cbaseline.json", "%2E%2E", "%2E"],
)
def test_encoded_traversal_never_leaves_results(path: str) -> None:
    response = client.get(f"/api/evals/files/{path}")
    assert response.status_code in (404, 422)
    assert b"exact_match_rate" not in response.content
