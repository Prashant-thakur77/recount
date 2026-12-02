"""tools.skills.golden_check: the JSON it writes and its verdict, with every subprocess mocked."""

from __future__ import annotations

import json
import os
import re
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

    def __init__(
        self,
        outputs: dict[str, tuple[int, str]],
        diff: str = "engine/recount_engine/money.py\nREADME.md",
        untracked: str = "",
    ) -> None:
        self.outputs = outputs
        self.diff = diff
        self.untracked = untracked
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        assert "VIRTUAL_ENV" not in kwargs.get("env", {}) or cmd[0] == "git"
        joined = " ".join(cmd)
        if cmd[0] == "git":
            if "rev-parse" in cmd:
                out = "deadbeef"
            elif "ls-files" in cmd:
                out = self.untracked
            else:
                out = self.diff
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


@pytest.fixture(autouse=True)
def checkout(tmp_path: Path) -> Path:
    """A minimal checkout: two parameter files and a golden set that calculates FY2027 only."""
    params = tmp_path / "engine" / "params"
    params.mkdir(parents=True)
    for year in (2024, 2027):
        (params / f"fy{year}.json").write_text(json.dumps({"fiscal_year": year}), "utf-8")
    golden = tmp_path / "data" / "golden"
    golden.mkdir(parents=True)
    (golden / "households.yaml").write_text(
        "cases:\n- id: g-1\n  household: {fiscal_year: 2027, unit_size: 1}\n", "utf-8"
    )
    return tmp_path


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
        "fiscal_years_changed": [],
        "fiscal_years_with_parameters": [2024, 2027],
        "fiscal_years_calculated": [2027],
        "base": "origin/main",
        "changed_files": ["README.md", "engine/recount_engine/money.py"],
        "guarded_files": ["engine/recount_engine/money.py"],
        "touches_guarded_paths": True,
    }
    assert [s["name"] for s in data["steps"]] == [s.name for s in golden_check.steps()]
    assert all(set(s) == {"name", "command", "cwd", "exit_code", "seconds", "output_tail"}
               for s in data["steps"])  # fmt: skip
    assert data["python_golden"] == {"passed": 37, "failed": 0, "skipped": 0, "failures": []}
    assert data["ts_golden"] == {"passed": 19, "failed": 0, "skipped": 0, "failures": []}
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
    assert data["inputs"]["fiscal_years_with_parameters"] == [2024, 2027]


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


# PR review findings (Qodo, PR #35)


def test_evidence_names_only_the_years_a_golden_or_corpus_record_calculates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, data = run_main(monkeypatch, tmp_path, FakeRun(outputs()))
    assert code == golden_check.EXIT_PASS
    assert data["inputs"]["fiscal_years_calculated"] == [2027]
    assert "fiscal_years_checked" not in data["inputs"]


def test_a_changed_year_nothing_calculates_means_stop_and_ask(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs(), diff="engine/params/fy2024.json")
    code, data = run_main(monkeypatch, tmp_path, fake, "--base", "origin/main")
    assert code == golden_check.EXIT_STOP
    assert data["inputs"]["fiscal_years_changed"] == [2024]
    assert any("FY2024" in reason for reason in data["stop_and_ask"])


def test_every_parameter_file_is_validated_including_a_new_year(tmp_path: Path) -> None:
    (tmp_path / "engine" / "params" / "fy2031.json").write_text("{}", "utf-8")
    (tmp_path / "engine" / "params" / "schema.json").write_text("{}", "utf-8")
    (validate,) = [s for s in golden_check.steps(root=tmp_path) if s.name == "params_sources"]
    assert validate.command[-3:] == (
        "engine/params/fy2024.json",
        "engine/params/fy2027.json",
        "engine/params/fy2031.json",
    )


def test_no_parameter_files_is_a_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for path in (tmp_path / "engine" / "params").glob("fy*.json"):
        path.unlink()
    code, data = run_main(monkeypatch, tmp_path, FakeRun(outputs()))
    assert code == golden_check.EXIT_FAIL
    assert any("no parameter files" in failure for failure in data["failures"])


@pytest.mark.parametrize(
    "path",
    [
        "lookback/replay.py",
        "api/auth/tokens.py",
        ".github/workflows/ci.yml",
        "evals/answer_keys/b1.sha256",
        "reference/src/calc.ts",
        "engine/params/fy2027.json",
    ],
)
def test_every_guarded_path_is_recorded_as_guarded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, path: str
) -> None:
    fake = FakeRun(outputs(), diff=f"README.md\n{path}")
    _, data = run_main(
        monkeypatch, tmp_path, fake, "--base", "origin/main", "--fiscal-year", "2027"
    )
    assert data["inputs"]["touches_guarded_paths"] is True
    assert data["inputs"]["guarded_files"] == [path]


@pytest.mark.parametrize(
    ("diff", "stops"),
    [
        (
            "engine/recount_engine/deductions.py\nreference/src/calc.ts",
            True,
        ),  # both engines: rule 4
        ("engine/recount_engine/deductions.py\nengine/tests/test_x.py", False),
        ("reference/src/calc.ts\nreference/test/x.test.ts", False),
        ("engine/params/fy2027.json\nreference/src/calc.ts", True),
    ],
)
def test_a_change_to_both_engines_stops_and_asks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, diff: str, stops: bool
) -> None:
    # AGENTS.md rule 4: engine/ and reference/ never change in the same pull request. A fresh
    # session ran this skill on a diff that touched both and it still passed; now it stops.
    fake = FakeRun(outputs(), diff=diff)
    code, data = run_main(
        monkeypatch, tmp_path, fake, "--base", "origin/main", "--fiscal-year", "2027"
    )
    rule4 = [s for s in data["stop_and_ask"] if "rule 4" in s]
    assert bool(rule4) is stops
    assert (code == golden_check.EXIT_STOP) is stops


def test_untracked_new_files_are_in_the_evidence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeRun(outputs(), diff="README.md", untracked="engine/recount_engine/new_rule.py")
    _, data = run_main(monkeypatch, tmp_path, fake, "--base", "origin/main")
    assert data["inputs"]["changed_files"] == ["README.md", "engine/recount_engine/new_rule.py"]
    assert data["inputs"]["touches_guarded_paths"] is True


@pytest.mark.parametrize(
    "override",
    [
        {"pytest": (0, "36 passed, 1 skipped in 0.5s\n")},
        {"pytest": (0, "36 passed, 1 xfailed in 0.5s\n")},
        {"vitest": (0, json.dumps({"numPassedTests": 18, "numFailedTests": 0,
                                   "numPendingTests": 1, "numTodoTests": 0}))},
        {"vitest": (0, json.dumps({"numPassedTests": 18, "numFailedTests": 0,
                                   "numPendingTests": 0, "numTodoTests": 1}))},
    ],
)  # fmt: skip
def test_a_skipped_golden_case_is_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, override: dict[str, tuple[int, str]]
) -> None:
    code, data = run_main(monkeypatch, tmp_path, FakeRun(outputs(**override)))
    assert code == golden_check.EXIT_FAIL and data["pass"] is False
    assert any("skipped" in failure for failure in data["failures"])


@pytest.mark.parametrize("base", ["--output=/tmp/x", "-p", "main; rm -rf /", "a b"])
def test_an_unsafe_base_ref_is_refused(tmp_path: Path, base: str) -> None:
    with pytest.raises(SystemExit):
        golden_check.main(["--ticket", "T-034", "--root", str(tmp_path), "--base", base])


def test_make_golden_passes_ticket_and_base_without_shell_interpolation() -> None:
    makefile = (golden_check.ROOT / "Makefile").read_text(encoding="utf-8")
    # Make itself never expands the values (a `$(shell ...)` inside one would run at parse
    # time, for any target); only the shell reads them, quoted, from the environment.
    for name in ("TICKET", "BASE"):
        assert f"$({name})" not in makefile and f"${{{name}}}" not in makefile
        assert not re.search(rf"^\S*:?\s*(?:export\s+)?{name}\s*[:?+]?=", makefile, re.M)
    block = makefile.split("\ngolden:", 1)[1].split("\n\n", 1)[0]
    recipe = "\n".join(line for line in block.splitlines() if line.startswith("\t"))
    assert '"$$TICKET"' in recipe and '"$${BASE:-origin/main}"' in recipe


@pytest.mark.parametrize("target", ["help", "golden"])
def test_make_never_expands_a_hostile_value_from_the_environment(
    tmp_path: Path, target: str
) -> None:
    """`make -n` expands every make reference in the recipe (running any `$(shell ...)`) but
    runs no shell line, so a recipe that let make expand TICKET or BASE would leave a marker."""
    marker = tmp_path / "ran"
    hostile = f"$(shell touch {marker})"
    env = {**os.environ, "TICKET": hostile, "BASE": hostile}
    done = subprocess.run(
        ["make", "-n", "-s", "-C", str(golden_check.ROOT), target],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0 and not marker.exists()


def test_a_failure_listing_the_calculated_years_still_writes_the_evidence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import tools.corpus

    def broken(seed: int, count: int) -> list[dict[str, Any]]:
        raise json.JSONDecodeError("Expecting value", "", 0)

    monkeypatch.setattr(tools.corpus, "corpus", broken)
    code, data = run_main(monkeypatch, tmp_path, FakeRun(outputs()))
    assert code == golden_check.EXIT_FAIL
    assert data["inputs"]["fiscal_years_calculated"] is None
    assert any("fiscal years calculated" in failure for failure in data["failures"])
