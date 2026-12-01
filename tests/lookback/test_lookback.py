"""The lookback: envelope, window, classification, history determinism, bisect, no adverse tools."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import pytest

from lookback import engine_at
from lookback.envelope import OutsideEnvelope, Remedy, check, discovery_window
from lookback.history import generate, history_hash
from lookback.run import bisect, classify

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"
WINDOW = discovery_window("2024-10")


def _remedy(**changes: Any) -> Remedy:
    base: dict[str, Any] = dict(
        record_id="U/2024-03", unit_id="U", month="2024-03", issued_cents=21600,
        correct_cents=21700, reference_cents=21700, remedy_cents=100, issuance_ledger_seq=7,
    )  # fmt: skip
    return Remedy(**{**base, **changes})


def test_a_remedy_inside_the_envelope_passes() -> None:
    assert check(_remedy(), WINDOW).remedy_cents == 100


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"remedy_cents": -100, "correct_cents": 21500}, "positive"),
        ({"remedy_cents": 0, "correct_cents": 21600}, "positive"),
        ({"month": "2023-09", "record_id": "U/2023-09"}, "outside the window"),
        ({"reference_cents": 21650}, "exceeds the reference"),
        ({"remedy_cents": 200}, "exceeds the reference"),
    ],
)
def test_the_envelope_refuses(changes: dict[str, Any], why: str) -> None:
    with pytest.raises(OutsideEnvelope, match=why):
        check(_remedy(**changes), WINDOW)


def test_discovery_window_is_the_anchor_month_and_the_12_before() -> None:
    assert len(WINDOW) == 13
    assert min(WINDOW) == "2023-10" and max(WINDOW) == "2024-10"
    assert "2023-09" not in WINDOW and "2024-11" not in WINDOW
    assert discovery_window("2025-01") >= {"2024-01", "2024-12", "2025-01"}


@pytest.mark.parametrize(
    ("issued", "fixed", "reference", "verdict"),
    [
        (21600, ("ELIGIBLE", 21700), ("ELIGIBLE", 21700), "UNDERPAID"),
        (21800, ("ELIGIBLE", 21700), ("ELIGIBLE", 21700), "OVERPAID"),
        (21700, ("ELIGIBLE", 21700), ("ELIGIBLE", 21700), "UNCHANGED"),
        (21600, ("ELIGIBLE", 21700), ("ELIGIBLE", 21800), "DISAGREE"),
        (21600, ("INCONCLUSIVE", None), ("ELIGIBLE", 21700), "INCONCLUSIVE"),
        (0, ("ELIGIBLE", 2300), ("INELIGIBLE", 0), "DISAGREE"),
    ],
)
def test_classification(
    issued: int, fixed: tuple[str, int | None], reference: tuple[str, int | None], verdict: str
) -> None:
    def outcome(pair: tuple[str, int | None]) -> dict[str, Any]:
        return {"status": pair[0], "allotment_cents": pair[1]}

    assert classify(issued, outcome(fixed), outcome(reference)) == verdict


@pytest.mark.skipif(not RAW.exists(), reason="needs make qc-download")
def test_history_is_determined_by_its_seed() -> None:
    a = history_hash(generate(1, limit=50))
    assert a == history_hash(generate(1, limit=50))
    assert a != history_hash(generate(2, limit=50))
    months = {d.month for d in generate(1, limit=1)}
    assert len(months) == 12 and min(months) == "2023-10" and max(months) == "2024-09"


def test_bisect_returns_the_first_release_with_the_wrong_amount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    amounts = {"r1": None, "r2": 21600, "r3": 21700}

    def fake_run(ref: str, records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {records[0]["id"]: {"status": "ELIGIBLE", "allotment_cents": amounts[ref]}}

    monkeypatch.setattr(engine_at, "run", fake_run)
    assert bisect(["r1", "r2", "r3"], {}, 21600) == "r2"
    assert bisect(["r1", "r3"], {}, 21600) is None


ADVERSE = re.compile(
    r"(reduce|lower|cut|decrease|terminate|close|suspend|claim|debt|recoup|recover|offset|deny)"
    r"_?(benefit|allotment|case|household)?",
    re.IGNORECASE,
)
ALLOWED = {"closed"}  # an appeal state name, not an action


def test_no_function_can_reduce_a_benefit_create_a_debt_or_close_a_case() -> None:
    """AGENTS.md rule 6: no code path for adverse actions in lookback/, api/ or factory/."""
    found = []
    for folder in ("lookback", "api", "factory"):
        for path in (ROOT / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                    continue
                if ADVERSE.search(node.name) and node.name not in ALLOWED:
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno} {node.name}")
    assert found == []


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="needs the git history and tags")
def test_the_tagged_releases_issue_the_appealed_amounts() -> None:
    household = {
        "fiscal_year": 2024, "unit_size": 1, "elderly_or_disabled_members": 1,
        "unearned_income_cents": 163700, "shelter_costs_cents": 191200, "assets_cents": 0,
        "categorically_eligible": True,
    }  # fmt: skip
    record = [{"id": "a", "household": household}]
    try:
        before = engine_at.run("engine-v0.1.0", record)["a"]
        after = engine_at.run("engine-v0.2.0", record)["a"]
    except Exception as exc:
        pytest.skip(f"releases not available: {exc}")
    assert (before["allotment_cents"], after["allotment_cents"]) == (21600, 21700)


def test_the_appellant_is_replayed_for_every_issued_month() -> None:
    from lookback.run import appellant_records, load_appeal

    appeal = load_appeal("A-001")
    records = appellant_records(appeal)
    assert [r.month for r in records] == appeal["issued_months"]
    assert {r.unit_id for r in records} == {"A-001"}
    assert all(r.household == appeal["household"] for r in records)


def test_a_failed_run_keeps_the_previous_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback import run as run_module

    previous = tmp_path / "A-001"
    previous.mkdir()
    (previous / "lookback.json").write_text("old", encoding="utf-8")

    def failing(args: Any, appeal: Any, out: Path) -> int:
        (out / "lookback.json").write_text("partial", encoding="utf-8")
        return 1

    monkeypatch.setattr(run_module, "_run", failing)
    argv = ["--appeal", "A-001", "--seed", "1", "--as-of", "2024-10-15",
            "--releases", "r1", "--fixed", "r1", "--out", str(tmp_path)]  # fmt: skip
    assert run_module.main(argv) == 1
    assert (previous / "lookback.json").read_text(encoding="utf-8") == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["A-001"]  # no staging left behind


def test_a_successful_run_replaces_the_previous_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback import run as run_module

    (tmp_path / "A-001").mkdir()
    (tmp_path / "A-001" / "stale.txt").write_text("old", encoding="utf-8")

    def succeeding(args: Any, appeal: Any, out: Path) -> int:
        (out / "lookback.json").write_text("new", encoding="utf-8")
        return 0

    monkeypatch.setattr(run_module, "_run", succeeding)
    argv = ["--appeal", "A-001", "--seed", "1", "--as-of", "2024-10-15",
            "--releases", "r1", "--fixed", "r1", "--out", str(tmp_path)]  # fmt: skip
    assert run_module.main(argv) == 0
    assert sorted(p.name for p in (tmp_path / "A-001").iterdir()) == ["lookback.json"]
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(".lock")) == ["A-001"]


def test_a_failed_swap_puts_the_previous_run_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback import run as run_module

    final = tmp_path / "A-001"
    final.mkdir()
    (final / "lookback.json").write_text("old", encoding="utf-8")
    staged = tmp_path / ".A-001.stage"
    staged.mkdir()
    real_rename = Path.rename

    def rename(self: Path, target: Any) -> Any:
        if self == staged:
            raise OSError("disk full")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError):
        run_module._publish(staged, final)
    assert (final / "lookback.json").read_text(encoding="utf-8") == "old"


def test_an_interrupted_swap_is_recovered_by_the_next_publish(tmp_path: Path) -> None:
    from lookback import run as run_module

    previous = tmp_path / "A-001.previous"
    previous.mkdir()
    (previous / "lookback.json").write_text("old", encoding="utf-8")
    staged = tmp_path / ".A-001.stage"
    staged.mkdir()
    (staged / "lookback.json").write_text("new", encoding="utf-8")
    run_module._publish(staged, tmp_path / "A-001")
    assert (tmp_path / "A-001" / "lookback.json").read_text(encoding="utf-8") == "new"
    assert not previous.exists()
