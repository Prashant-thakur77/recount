"""tools.skills.golden_check: the JSON it writes and its verdict, with every subprocess mocked."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tools.skills import golden_check

PYTEST_OK = "....\n37 passed in 0.52s\n"
PYTEST_FAIL = (
    "..F.\nFAILED engine/tests/test_engine_golden.py::test_golden_household[cbpp-3]\n"
    "1 failed, 36 passed in 0.6s\n"
)
PYTEST_NO_SOURCE = (
    "FAILED engine/tests/test_engine_golden.py::"
    "test_every_case_cites_a_source_and_shows_its_working[g-07]\n1 failed, 36 passed in 0.6s\n"
)
VITEST_OK = json.dumps(
    {"numPassedTests": 19, "numFailedTests": 0, "numRuntimeErrorTestSuites": 0, "testResults": []}
)
VITEST_FAIL = json.dumps(
    {
        "numPassedTests": 18,
        "numFailedTests": 1,
        "testResults": [
            {"assertionResults": [{"status": "failed", "fullName": "golden households g-03"}]}
        ],
    }
)
COMPARE_OK = json.dumps(
    {"seed": 20270, "corpus_count": 10000, "golden_count": 18, "compared": 10138, "agree": 10138,
     "disagree": 0, "corpus_sha256": "ab"}
)  # fmt: skip
COMPARE_BAD = json.dumps(
    {"seed": 20270, "corpus_count": 10000, "golden_count": 18, "compared": 10138, "agree": 10137,
     "disagree": 1, "first_disagreements": [{"record": {"id": "x"}}]}
)  # fmt: skip


class FakeRun:
    """Stands in for subprocess.run: answers each step by its name, records every call."""

    def __init__(self, outputs: dict[str, tuple[int, str]]) -> None:
        self.outputs = outputs
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        assert "VIRTUAL_ENV" not in kwargs.get("env", {}) or cmd[0] == "git"
        joined = " ".join(cmd)
        if cmd[0] == "git":
            out = "deadbeef" if "rev-parse" in cmd else "engine/recount_engine/money.py\nREADME.md"
            return subprocess.CompletedProcess(cmd, 0, out, "")
        for key, (code, out) in self.outputs.items():
            if key in joined:
                return subprocess.CompletedProcess(cmd, code, out, "")
        raise AssertionError(f"unexpected command {joined}")


def outputs(**overrides: tuple[int, str]) -> dict[str, tuple[int, str]]:
    base = {
        "verify": (0, "4/4 invariants passed"),
        "tools.params.validate": (0, "ok"),
        "pytest": (0, PYTEST_OK),
        "vitest": (0, VITEST_OK),
        "compare": (0, COMPARE_OK),
    }
    base.update(overrides)
    return base


def run_main(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fake: FakeRun, *extra: str
) -> tuple[int, dict[str, Any]]:
    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere/else")
    out = tmp_path / "golden.json"
    code = golden_check.main(
        ["--ticket", "T-034", "--root", str(tmp_path), "--out", str(out), *extra]
    )
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_the_steps_are_the_skill_steps_in_order() -> None:
    names = [step.name for step in golden_check.steps()]
    assert names == [
        "verify",
        "params_sources",
        "python_golden",
        "ts_golden",
        "engine_vs_reference",
    ]
    commands = [" ".join(step.command) for step in golden_check.steps()]
    assert commands[0] == "make -s verify"
    assert "engine/tests/test_engine_golden.py" in commands[2]
    assert commands[3].startswith("npx vitest run test/golden.test.ts")
    assert golden_check.steps()[3].cwd == "reference"
    assert commands[4] == "make -s compare SEED=20270 COUNT=10000"


def test_a_clean_run_passes_and_writes_the_documented_shape(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs())
    code, data = run_main(monkeypatch, tmp_path, fake, "--base", "origin/main")
    assert code == golden_check.EXIT_PASS
    assert set(data) == {
        "skill", "ticket", "git_head", "started", "finished", "inputs", "steps",
        "python_golden", "ts_golden", "engine_vs_reference", "stop_and_ask", "failures", "pass",
    }  # fmt: skip
    assert data["skill"] == "golden-household-check" and data["ticket"] == "T-034"
    assert data["git_head"] == "deadbeef"
    assert data["inputs"] == {
        "fiscal_years_changed": None,
        "fiscal_years_checked": [2024, 2027],
        "base": "origin/main",
        "changed_files": ["README.md", "engine/recount_engine/money.py"],
        "touches_guarded_paths": True,
    }
    assert [s["name"] for s in data["steps"]] == [s.name for s in golden_check.steps()]
    assert all(set(s) == {"name", "command", "cwd", "exit_code", "seconds", "output_tail"}
               for s in data["steps"])  # fmt: skip
    assert data["python_golden"] == {"passed": 37, "failed": 0, "failures": []}
    assert data["ts_golden"] == {"passed": 19, "failed": 0, "failures": []}
    assert data["engine_vs_reference"]["disagree"] == 0
    assert data["engine_vs_reference"]["compared"] == 10138
    assert data["pass"] is True and data["failures"] == [] and data["stop_and_ask"] == []


def test_every_step_runs_even_after_a_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs(verify=(1, "1/4 invariants failed")))
    code, data = run_main(monkeypatch, tmp_path, fake)
    assert code == golden_check.EXIT_FAIL
    assert len([c for c in fake.calls if c[0] != "git"]) == 5
    assert data["failures"] == ["verify: exit 1"]


def test_a_golden_failure_in_either_engine_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs(pytest=(1, PYTEST_FAIL), vitest=(1, VITEST_FAIL)))
    code, data = run_main(monkeypatch, tmp_path, fake)
    assert code == golden_check.EXIT_FAIL and data["pass"] is False
    assert data["python_golden"]["failed"] == 1
    assert data["python_golden"]["failures"] == [
        "engine/tests/test_engine_golden.py::test_golden_household[cbpp-3]"
    ]
    assert data["ts_golden"]["failures"] == ["golden households g-03"]


def test_a_disagreement_fails_and_means_stop_and_ask(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs(compare=(1, COMPARE_BAD)))
    code, data = run_main(monkeypatch, tmp_path, fake)
    assert code == golden_check.EXIT_STOP and data["pass"] is False
    assert data["engine_vs_reference"]["disagree"] == 1
    assert data["engine_vs_reference"]["first_disagreements"] == [{"record": {"id": "x"}}]
    assert any("rule 4" in reason for reason in data["stop_and_ask"])


def test_without_a_base_the_changed_files_are_unknown_not_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, data = run_main(monkeypatch, tmp_path, FakeRun(outputs()), "--fiscal-year", "2027")
    assert code == golden_check.EXIT_PASS
    assert data["inputs"]["changed_files"] is None
    assert data["inputs"]["touches_guarded_paths"] is None
    assert data["inputs"]["fiscal_years_changed"] == [2027]
    assert data["inputs"]["fiscal_years_checked"] == [2024, 2027]


def test_an_unresolvable_base_is_a_failure_not_an_empty_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs())

    def no_base(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "diff"]:
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: bad revision")
        return fake(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", no_base)
    out = tmp_path / "golden.json"
    args = ["--ticket", "T-034", "--root", str(tmp_path), "--out", str(out), "--base", "nope"]
    assert golden_check.main(args) == golden_check.EXIT_FAIL
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["inputs"]["changed_files"] is None
    assert data["failures"] == ["changed files: base ref 'nope' cannot be resolved"]


def test_unreadable_compare_output_is_never_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs(compare=(0, "not json")))
    code, data = run_main(monkeypatch, tmp_path, fake)
    assert code == golden_check.EXIT_FAIL
    assert data["engine_vs_reference"]["disagree"] is None


def test_zero_golden_tests_is_not_a_pass(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeRun(outputs(pytest=(0, "no tests ran in 0.01s")))
    code, _ = run_main(monkeypatch, tmp_path, fake)
    assert code == golden_check.EXIT_FAIL


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"tools.params.validate": (1, "1 problem(s)")}, "parameter"),
        ({"pytest": (1, PYTEST_NO_SOURCE)}, "golden case has no source"),
    ],
)
def test_a_missing_source_means_stop_and_ask(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    override: dict[str, tuple[int, str]],
    reason: str,
) -> None:
    fake = FakeRun(outputs(**override))
    code, data = run_main(monkeypatch, tmp_path, fake)
    assert code == golden_check.EXIT_STOP
    assert any(reason in item for item in data["stop_and_ask"])
    assert data["pass"] is False


def test_a_missing_tool_is_recorded_not_raised(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def no_npx(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "npx":
            raise FileNotFoundError("npx")
        return FakeRun(outputs())(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", no_npx)
    out = tmp_path / "golden.json"
    code = golden_check.main(["--ticket", "T-034", "--root", str(tmp_path), "--out", str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert code == golden_check.EXIT_FAIL
    assert data["steps"][3]["exit_code"] == 127


def test_the_default_output_is_the_ticket_evidence_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(subprocess, "run", FakeRun(outputs()))
    assert golden_check.main(["--ticket", "T-099", "--root", str(tmp_path)]) == 0
    assert (tmp_path / "evidence" / "runs" / "T-099" / "golden.json").is_file()


def test_a_malformed_ticket_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        golden_check.main(["--ticket", "../../etc", "--root", str(tmp_path)])


def test_the_local_checkout_path_is_kept_out_of_the_evidence(tmp_path: Path) -> None:
    def echo(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, f"{tmp_path}/reference/test/x.ts failed", "")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(subprocess, "run", echo)
        result = golden_check.run_step(golden_check.steps()[0], tmp_path)
    assert str(tmp_path) not in result["stdout"]
    assert result["stdout"] == "reference/test/x.ts failed"


def test_evidence_without_the_checked_commit_is_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs())

    def no_head(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: not a git repository")
        return fake(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", no_head)
    out = tmp_path / "golden.json"
    assert golden_check.main(["--ticket", "T-034", "--root", str(tmp_path), "--out", str(out)]) == 1
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["git_head"] is None and data["pass"] is False
