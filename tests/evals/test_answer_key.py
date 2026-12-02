"""The E3 answer key: scored from the correct engines, independent of the lookback code."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from evals import answer_key
from evals.answer_key import amount, canonical, hash_lines, score_rows
from evals.mutants import base_commit
from lookback.history import Determination

ROOT = Path(__file__).resolve().parents[2]


def _row(unit: str, month: str) -> Determination:
    return Determination(
        record_id=f"{unit}/{month}", unit_id=unit, month=month, issuance_date=f"{month}-01",
        household={}, options={},
    )  # fmt: skip


def test_ineligible_issues_nothing() -> None:
    assert amount("INELIGIBLE", None) == 0 and amount("INELIGIBLE", 0) == 0
    assert amount("ELIGIBLE", 2300) == 2300


def test_rows_are_scored_against_the_reference_where_the_python_engine_agrees() -> None:
    history = [_row("U1", "2024-01"), _row("U1", "2024-02"), _row("U2", "2024-01"),
               _row("U3", "2024-01"), _row("U4", "2024-01"), _row("U5", "2024-01"),
               _row("U6", "2024-01")]  # fmt: skip
    issued = {
        "U1/2024-01": ("ELIGIBLE", 21600), "U1/2024-02": ("ELIGIBLE", 21700),
        "U2/2024-01": ("ELIGIBLE", 30000), "U3/2024-01": ("INCONCLUSIVE", None),
        "U4/2024-01": ("ELIGIBLE", 100), "U5/2024-01": ("INELIGIBLE", 0),
        "U6/2024-01": ("ELIGIBLE", 5000),
    }  # fmt: skip
    truth = {
        "U1/2024-01": ("ELIGIBLE", 21700), "U1/2024-02": ("ELIGIBLE", 21700),
        "U2/2024-01": ("ELIGIBLE", 29000), "U3/2024-01": ("ELIGIBLE", 100),
        "U4/2024-01": ("INCONCLUSIVE", None), "U5/2024-01": ("ELIGIBLE", 2300),
        "U6/2024-01": ("ELIGIBLE", 5100),
    }  # fmt: skip
    python = {**truth, "U6/2024-01": ("ELIGIBLE", 5200)}  # the correct engines disagree on U6
    scored = score_rows(history, issued, python, truth)
    assert [r["record"] for r in scored["underpaid"]] == ["U1/2024-01", "U5/2024-01"]
    assert scored["underpaid"][1] == {
        "record": "U5/2024-01", "unit": "U5", "month": "2024-01",
        "issued_cents": 0, "correct_cents": 2300,
    }  # fmt: skip
    assert [r["record"] for r in scored["overpaid"]] == ["U2/2024-01"]
    assert scored["not_scored"] == {
        "mutant_inconclusive": 1, "truth_inconclusive": 1, "engines_disagree": 1,
    }  # fmt: skip
    assert [(r["record"], r["why"]) for r in scored["contested"]] == [
        ("U4/2024-01", "truth_inconclusive"), ("U6/2024-01", "engines_disagree"),
    ]  # fmt: skip
    assert scored["contested"][1]["reference"] == ["ELIGIBLE", 5100]
    assert scored["counts"]["underpaid_households"] == 2
    assert scored["counts"]["underpaid_cents"] == 100 + 2300


def test_keys_are_canonical_and_hashed_in_sha256sum_format() -> None:
    a = canonical({"b": 1, "a": [1, 2]})
    assert a == b'{"a":[1,2],"b":1}\n' and json.loads(a) == {"a": [1, 2], "b": 1}
    lines = hash_lines({"B2": b"two", "B1": b"one", "B3": "blocked: no table"})
    assert lines.splitlines() == [
        f"{answer_key.sha256(b'one')}  B1.json",
        f"{answer_key.sha256(b'two')}  B2.json",
    ]


def test_the_answer_key_shares_no_code_with_the_lookback() -> None:
    """Only the history generator (the shared input data) may come from lookback/."""
    tree = ast.parse((ROOT / "evals" / "answer_key.py").read_text(encoding="utf-8"))
    from_lookback = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("lookback"):
            from_lookback.add(node.module)
        if isinstance(node, ast.Import):
            from_lookback |= {a.name for a in node.names if a.name.startswith("lookback")}
    assert from_lookback == {"lookback.history"}


def test_answer_keys_are_kept_out_of_the_tracked_tree_until_the_run() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/answer_keys/" in ignored
    assert answer_key.KEYS == ROOT / "data" / "answer_keys"


def test_keys_that_do_not_match_the_recorded_hashes_are_never_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(answer_key, "KEYS", tmp_path / "keys")
    monkeypatch.setattr(answer_key, "HASHES", tmp_path / "hashes")
    monkeypatch.setattr(answer_key, "ROOT", tmp_path)
    first, changed = b'{"counts":{"rows":1}}', b'{"counts":{"rows":2}}'
    built: dict[str, bytes | str] = {"B1": first, "B3": "blocked"}
    monkeypatch.setattr(answer_key, "build", lambda run, seed: dict(built))

    assert answer_key.main(["--run", "r", "--check"]) == 1  # no hashes recorded yet
    assert not (tmp_path / "keys").exists()
    assert answer_key.main(["--run", "r"]) == 0
    assert (tmp_path / "keys" / "r" / "B1.json").read_bytes() == first
    recorded = (tmp_path / "hashes" / "r.sha256").read_text(encoding="utf-8")

    built["B1"] = changed
    for argv in (["--run", "r", "--check"], ["--run", "r"]):
        assert answer_key.main(argv) == 1
        assert (tmp_path / "keys" / "r" / "B1.json").read_bytes() == first
        assert (tmp_path / "hashes" / "r.sha256").read_text(encoding="utf-8") == recorded

    built["B1"] = first
    assert answer_key.main(["--run", "r", "--check"]) == 0


def test_the_python_truth_is_pinned_to_the_base_release_not_the_working_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An edit to engine/ must not move the truth: the key runs the engine at BASE_RELEASE."""
    import subprocess

    try:
        commit = base_commit()
    except subprocess.CalledProcessError:
        pytest.skip("needs the git history and tags")
    tree = ast.parse((ROOT / "evals" / "answer_key.py").read_text(encoding="utf-8"))
    imported = {
        name
        for node in ast.walk(tree)
        for name in (
            [node.module or ""] if isinstance(node, ast.ImportFrom)
            else [a.name for a in node.names] if isinstance(node, ast.Import) else []
        )
    }  # fmt: skip
    assert "recount_engine" not in imported  # never the working tree's engine in-process

    seen: list[Path] = []

    def fake_issue(root: Path, rows: list[dict[str, object]]) -> dict[str, tuple[str, int]]:
        seen.append(root)
        for name in ("engine/recount_engine/deductions.py", "engine/params/fy2024.json"):
            pinned = subprocess.run(
                ["git", "-C", str(ROOT), "show", f"{commit}:{name}"],
                check=True, capture_output=True,
            ).stdout  # fmt: skip
            assert (root / name).read_bytes() == pinned
        return {"r": ("ELIGIBLE", 1)}

    monkeypatch.setattr(answer_key, "issue", fake_issue)
    assert answer_key.python_truth([{"id": "r"}]) == {"r": ("ELIGIBLE", 1)}
    assert len(seen) == 1 and ROOT not in seen[0].resolve().parents
