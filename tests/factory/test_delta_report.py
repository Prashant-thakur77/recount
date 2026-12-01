"""Benefit delta: base and head engines in separate processes, and the No Silent Reductions rule."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from factory import delta_report
from factory.delta_report import Outcome, classify, compare, summarize, verdict

# A stand-in engine package: allotment = max_cents - income_cents // 3, or INCONCLUSIVE when
# income is unknown. The head version below lowers one household's benefit.
FAKE_ENGINE = """
from types import SimpleNamespace


class _Model(dict):
    @classmethod
    def model_validate(cls, data):
        return cls(data)


class Household(_Model):
    pass


class Options(_Model):
    pass


def calculate(household, options):
    if household.get("income_cents") is None:
        return SimpleNamespace(
            status=SimpleNamespace(value="INCONCLUSIVE"), allotment_cents=None, lines=[]
        )
    allotment = household["max_cents"] - household["income_cents"] // 3
    PENALTY
    return SimpleNamespace(
        status=SimpleNamespace(value="ELIGIBLE"), allotment_cents=allotment, lines=[]
    )
"""
HEAD_CUT = 'if household.get("id") == "cut": allotment -= 500'


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit_engine(repo: Path, penalty: str) -> str:
    package = repo / "engine" / "recount_engine"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text(FAKE_ENGINE.replace("PENALTY", penalty), "utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "engine")
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str, str]:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "test")
    base = _commit_engine(root, "pass")
    head = _commit_engine(root, HEAD_CUT)
    return root, base, head


RECORDS: list[dict[str, Any]] = [
    {"id": "golden:same", "household": {"id": "same", "max_cents": 30000, "income_cents": 0}},
    {"id": "golden:cut", "household": {"id": "cut", "max_cents": 30000, "income_cents": 3000}},
    {"id": "seeded:unknown", "household": {"id": "unknown", "max_cents": 30000}},
]


def _report(repo: tuple[Path, str, str]) -> dict[str, Any]:
    root, base, head = repo
    return delta_report.delta(root, base, head, RECORDS)


def test_a_fake_base_head_pair_where_one_household_drops_fails(
    repo: tuple[Path, str, str],
) -> None:
    report = _report(repo)
    assert report["totals"]["down"] == 1 and report["totals"]["unchanged"] == 2
    assert report["largest_decreases"][0]["id"] == "golden:cut"
    assert report["largest_decreases"][0]["change_cents"] == -500
    result = verdict(report, {31: {"feature"}})
    assert result["ok"] is False
    assert "#31" in result["reason"] and "reduces-benefit" in result["reason"]


def test_the_same_drop_passes_when_a_linked_issue_has_reduces_benefit(
    repo: tuple[Path, str, str],
) -> None:
    report = _report(repo)
    result = verdict(report, {31: {"feature"}, 40: {"reduces-benefit"}})
    assert result["ok"] is True and result["reduces_benefit_issues"] == [40]
    assert "human must approve" in result["reason"]


def test_no_linked_issue_at_all_fails_a_drop(repo: tuple[Path, str, str]) -> None:
    assert verdict(_report(repo), {})["ok"] is False


def test_the_two_engines_run_from_their_own_commits(repo: tuple[Path, str, str]) -> None:
    root, base, head = repo
    report = delta_report.delta(root, head, base, RECORDS)  # swapped: the cut is undone
    assert report["totals"]["up"] == 1 and report["totals"]["down"] == 0
    assert verdict(report, {})["ok"] is True


def test_markdown_names_the_household_and_the_verdict(repo: tuple[Path, str, str]) -> None:
    report = _report(repo)
    report["verdict"] = verdict(report, {})
    text = delta_report.render_markdown(report)
    assert text.startswith(delta_report.MARKER)
    assert "**FAIL**" in text and "`golden:cut`" in text and "-$5.00" in text


def _o(status: str | None, cents: int | None, error: str | None = None) -> Outcome:
    return Outcome("x", status, cents, None, error)


@pytest.mark.parametrize(
    ("base", "head", "kind", "change"),
    [
        (_o("ELIGIBLE", 30000), _o("ELIGIBLE", 30100), "up", 100),
        (_o("ELIGIBLE", 30000), _o("ELIGIBLE", 29900), "down", -100),
        (_o("ELIGIBLE", 30000), _o("ELIGIBLE", 30000), "unchanged", 0),
        (_o("ELIGIBLE", 30000), _o("INELIGIBLE", None), "down", -30000),
        (_o("INELIGIBLE", None), _o("ELIGIBLE", 2500), "up", 2500),
        # Losing a determined allotment is a decrease of the whole amount.
        (_o("ELIGIBLE", 30000), _o("INCONCLUSIVE", None), "down", -30000),
        (_o("ELIGIBLE", 30000), _o(None, None, "boom"), "down", -30000),
        (_o("INCONCLUSIVE", None), _o("ELIGIBLE", 100), "undetermined", 0),
        (_o("INELIGIBLE", None), _o("INCONCLUSIVE", None), "undetermined", 0),
        (_o("INCONCLUSIVE", None), _o("INCONCLUSIVE", None), "unchanged", 0),
    ],
)
def test_classify(base: Outcome, head: Outcome, kind: str, change: int) -> None:
    result = classify("qc:1", base, head)
    assert (result.kind, result.change_cents, result.corpus) == (kind, change, "qc_fy2024")


def test_an_engine_error_makes_the_delta_unverifiable() -> None:
    base = {"qc:1": Outcome("qc:1", None, None, None, "ValidationError: extra field")}
    head = {"qc:1": Outcome("qc:1", "ELIGIBLE", 100)}
    report = summarize(compare(base, head), base, head)
    assert report["totals"]["down"] == 0
    result = verdict(report, {1: {"reduces-benefit"}})
    assert result["ok"] is False and "cannot be verified" in result["reason"]


def test_totals_add_up_by_corpus() -> None:
    base = {
        "qc:1": Outcome("qc:1", "ELIGIBLE", 1000),
        "qc:2": Outcome("qc:2", "ELIGIBLE", 1000),
        "golden:a": Outcome("golden:a", "ELIGIBLE", 500),
    }
    head = {
        "qc:1": Outcome("qc:1", "ELIGIBLE", 1300),
        "qc:2": Outcome("qc:2", "ELIGIBLE", 900),
        "golden:a": Outcome("golden:a", "ELIGIBLE", 500),
    }
    report = summarize(compare(base, head), base, head)
    assert report["corpora"]["qc_fy2024"] == {
        "units": 2, "up": 1, "down": 1, "unchanged": 0, "undetermined": 0,
        "total_change_cents": 200,
    }  # fmt: skip
    assert report["totals"]["total_change_cents"] == 200
    assert [c["id"] for c in report["changes"]] == ["qc:1", "qc:2"]


def test_golden_check_compares_with_the_hand_worked_values() -> None:
    cases = [
        {"id": "a", "expected": {"status": "ELIGIBLE", "allotment_cents": 500}},
        {"id": "b", "expected": {"status": "ELIGIBLE", "allotment_cents": 500,
                                 "net_income_cents": 10}},
    ]  # fmt: skip
    head = {
        "golden:a": Outcome("golden:a", "ELIGIBLE", 500, 0),
        "golden:b": Outcome("golden:b", "ELIGIBLE", 500, 11),
    }
    assert delta_report.golden_check(cases, head) == {"passed": 1, "total": 2, "failed": ["b"]}


def test_dollars_formats_integer_cents() -> None:
    assert delta_report.dollars(-123456) == "-$1,234.56"
    assert delta_report.dollars(5, signed=True) == "+$0.05"
    assert delta_report.dollars(None) == "n/a"


def test_qc_records_use_the_e1_mapping_and_skip_exclusions(tmp_path: Path) -> None:
    header = (
        "HHLDNO,STATE,FSUSIZE,FSNELDER,FSNDIS,FSEARN,FSUNEARN,FSDEPDED,FSCSDED,EXCL_FSCSDED,"
        "FSMEDEXP,FSSLTEXP,HOMEDED,FSASSET,CAT_ELIG,MN_FIP,SSI_CAP,BENMAX"
    )
    rows = ["7,9,1,1,0,0,1637,0,0,0,0,1912,1,0,2,0,0,291", "8,27,1,0,0,0,0,0,0,0,0,0,1,0,2,1,0,291"]
    path = tmp_path / "qc.csv"
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    records = delta_report.qc_records(path)
    assert [r["id"] for r in records] == ["qc:7"]  # 8 is MFIP, which E1 excludes
    assert records[0]["household"]["unearned_income_cents"] == 163700


def test_the_engine_under_test_gets_no_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    env = delta_report._engine_env()
    assert "GH_TOKEN" not in env and "GITHUB_TOKEN" not in env and "PATH" in env


def test_a_delta_that_cannot_be_computed_fails_and_is_reported(
    repo: tuple[Path, str, str], tmp_path: Path
) -> None:
    out, markdown = tmp_path / "delta.json", tmp_path / "delta.md"
    code = delta_report.main(
        [
            "--base", "no-such-commit", "--require-qc", "--qc-csv", str(tmp_path / "missing.csv"),
            "--out", str(out), "--markdown", str(markdown),
        ]
    )  # fmt: skip
    assert code == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["verdict"]["ok"] is False and "missing.csv" in report["error"]
    text = markdown.read_text(encoding="utf-8")
    assert text.startswith(delta_report.MARKER) and "**FAIL**" in text


def test_the_head_golden_file_is_read_as_data(repo: tuple[Path, str, str]) -> None:
    root, _, head = repo
    assert delta_report._head_golden(root, head) is None  # the fake repo has no golden file


def test_a_stuck_engine_is_stopped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: dict[str, Any] = {}

    def fake_run(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(subprocess.TimeoutExpired):
        delta_report.run_engine(tmp_path, RECORDS)
    assert seen["timeout"] == delta_report.ENGINE_TIMEOUT_SECONDS
