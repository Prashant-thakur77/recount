"""The golden-household-check skill as one command (SPEC 8.2).

    python -m tools.skills.golden_check --ticket T-034 [--fiscal-year 2027] [--base origin/main]

Runs, in order and always all of them so the evidence is complete:

1. `make verify` (repository invariants), plus the parameter-file validation, whose failure
   means a parameter may lack its source;
2. the Python golden households (`pytest engine/tests/test_engine_golden.py`);
3. the TypeScript golden households (`npx vitest run test/golden.test.ts` in `reference/`);
4. engine vs reference on the golden set plus the seeded corpus (`make compare`);

then writes `evidence/runs/<ticket>/golden.json`.

Pass: every step exits 0, every golden case passes in both engines and the engines have 0
disagreements. Exit status: 0 pass, 1 fail, 2 stop and ask the maintainer (a parameter or a
golden case without a source).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SEED = 20270
COUNT = 10_000
PARAM_FILES = ("engine/params/fy2027.json", "engine/params/fy2024.json")
DEFAULT_FISCAL_YEARS = sorted(int(Path(name).stem.removeprefix("fy")) for name in PARAM_FILES)
GUARDED_PREFIXES = ("engine/", "reference/")
PYTHON_GOLDEN = "engine/tests/test_engine_golden.py"
SOURCE_TEST = "test_every_case_cites_a_source_and_shows_its_working"
EXIT_PASS, EXIT_FAIL, EXIT_STOP = 0, 1, 2
_TICKET = re.compile(r"^T-\d+[A-Za-z0-9-]*$")


@dataclass(frozen=True)
class Step:
    name: str
    command: tuple[str, ...]
    cwd: str = "."


def steps(seed: int = SEED, count: int = COUNT) -> tuple[Step, ...]:
    uv = ("uv", "run", "--frozen")
    return (
        Step("verify", ("make", "-s", "verify")),
        Step("params_sources", (*uv, "python", "-m", "tools.params.validate", *PARAM_FILES)),
        Step("python_golden", (*uv, "pytest", PYTHON_GOLDEN, "-rfE")),
        Step(
            "ts_golden",
            ("npx", "vitest", "run", "test/golden.test.ts", "--reporter=json"),
            cwd="reference",
        ),
        Step(
            "engine_vs_reference",
            ("make", "-s", "compare", f"SEED={seed}", f"COUNT={count}"),
        ),
    )


def run_step(step: Step, root: Path) -> dict[str, Any]:
    """Run one step; a missing executable is recorded as exit code 127, never raised."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    started = time.monotonic()
    try:
        done = subprocess.run(
            list(step.command),
            cwd=root / step.cwd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        code, stdout, stderr = done.returncode, done.stdout, done.stderr
    except OSError as exc:
        code, stdout, stderr = 127, "", str(exc)
    # Evidence is committed: keep it free of the local checkout path.
    prefix = f"{root}/"
    stdout, stderr = stdout.replace(prefix, ""), stderr.replace(prefix, "")
    return {
        "name": step.name,
        "command": " ".join(step.command),
        "cwd": step.cwd,
        "exit_code": code,
        "seconds": round(time.monotonic() - started, 1),
        "stdout": stdout,
        "stderr": stderr,
    }


def pytest_counts(output: str) -> dict[str, Any]:
    """Counts from pytest's summary line and the names of failed tests."""
    counts = {
        kind: int(match.group(1)) if (match := re.search(rf"(\d+) {kind}", output)) else 0
        for kind in ("passed", "failed", "error")
    }
    failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", output, re.MULTILINE)
    return {
        "passed": counts["passed"],
        "failed": counts["failed"] + counts["error"],
        "failures": failed,
    }


def vitest_counts(output: str) -> dict[str, Any]:
    """Counts from vitest's JSON reporter; unreadable output counts as one failure."""
    start = output.find("{")
    try:
        report = json.loads(output[start:]) if start >= 0 else None
    except json.JSONDecodeError:
        report = None
    if not isinstance(report, dict):
        return {"passed": 0, "failed": 1, "failures": ["vitest output was not JSON"]}
    failures = [
        test.get("fullName", "?")
        for suite in report.get("testResults", [])
        for test in suite.get("assertionResults", [])
        if test.get("status") == "failed"
    ]
    return {
        "passed": int(report.get("numPassedTests", 0)),
        "failed": int(report.get("numFailedTests", 0))
        + int(report.get("numRuntimeErrorTestSuites", 0)),
        "failures": failures,
    }


def compare_counts(output: str) -> dict[str, Any]:
    """The JSON report printed by tools.compare_engines; unreadable output is not a pass."""
    start = output.find("{")
    try:
        report = json.loads(output[start:]) if start >= 0 else None
    except json.JSONDecodeError:
        report = None
    if not isinstance(report, dict) or "disagree" not in report:
        return {"compared": 0, "agree": 0, "disagree": None, "first_disagreements": []}
    return {
        "seed": report.get("seed"),
        "corpus_count": report.get("corpus_count"),
        "corpus_sha256": report.get("corpus_sha256"),
        "golden_count": report.get("golden_count"),
        "compared": int(report["compared"]),
        "agree": int(report["agree"]),
        "disagree": int(report["disagree"]),
        "first_disagreements": report.get("first_disagreements", [])[:3],
    }


def _git(root: Path, *args: str) -> str | None:
    """Output of a git command, or None when git is missing or the command fails."""
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def changed_files(root: Path, base: str | None) -> list[str] | None:
    """Files changed against the merge-base with `base`, working tree included.

    None when no base is given or the base cannot be resolved, so the evidence never shows an
    empty list that only means "unknown".
    """
    if not base:
        return None
    out = _git(root, "diff", "--name-only", "--merge-base", base)
    if out is None:
        return None
    return sorted(line for line in out.splitlines() if line)


def evaluate(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Turn step results into the golden.json verdict."""
    by_name = {r["name"]: r for r in results}
    python = pytest_counts(by_name["python_golden"]["stdout"])
    ts = vitest_counts(by_name["ts_golden"]["stdout"])
    engines = compare_counts(by_name["engine_vs_reference"]["stdout"])

    stop_and_ask: list[str] = []
    if by_name["params_sources"]["exit_code"] != 0:
        stop_and_ask.append(
            "a parameter file fails validation: a value may lack its source "
            "(AGENTS.md rule 3); see params_sources output"
        )
    if any(SOURCE_TEST in name for name in python["failures"]):
        stop_and_ask.append("a golden case has no source URL, document or retrieved date")

    failures = [f"{r['name']}: exit {r['exit_code']}" for r in results if r["exit_code"] != 0]
    if python["failed"] or not python["passed"]:
        failures.append(f"python golden: {python['failed']} failed, {python['passed']} passed")
    if ts["failed"] or not ts["passed"]:
        failures.append(f"ts golden: {ts['failed']} failed, {ts['passed']} passed")
    if engines["disagree"]:
        stop_and_ask.append(
            f"the engine and the reference disagree on {engines['disagree']} household(s): "
            "never edit one engine to agree with the other (AGENTS.md rule 4)"
        )
    if engines["disagree"] != 0 or not engines["compared"]:
        failures.append(f"engine vs reference: {engines['disagree']} disagreements")
    return {
        "python_golden": python,
        "ts_golden": ts,
        "engine_vs_reference": engines,
        "stop_and_ask": stop_and_ask,
        "failures": failures,
        "pass": not failures and not stop_and_ask,
    }


def _tail(text: str, lines: int = 20, chars: int = 2000) -> str:
    return "\n".join(text.splitlines()[-lines:])[-chars:]


def report(
    ticket: str,
    fiscal_years: list[int] | None,
    base: str | None,
    changed: list[str] | None,
    head: str | None,
    results: list[dict[str, Any]],
    started: str,
    finished: str,
) -> dict[str, Any]:
    verdict = evaluate(results)
    if base and changed is None:
        verdict["failures"].append(f"changed files: base ref {base!r} cannot be resolved")
    if not head:
        verdict["failures"].append("git_head: the checked commit cannot be read (git rev-parse)")
    verdict["pass"] = verdict["pass"] and not verdict["failures"]
    return {
        "skill": "golden-household-check",
        "ticket": ticket,
        "git_head": head,
        "started": started,
        "finished": finished,
        "inputs": {
            # The years the change touches (None: not given). Every step checks every year
            # regardless: the golden set and the parameter validation cover fiscal_years_checked.
            "fiscal_years_changed": fiscal_years,
            "fiscal_years_checked": DEFAULT_FISCAL_YEARS,
            "base": base,
            "changed_files": changed,
            "touches_guarded_paths": None
            if changed is None
            else any(f.startswith(GUARDED_PREFIXES) for f in changed),
        },
        "steps": [
            {
                "name": r["name"],
                "command": r["command"],
                "cwd": r["cwd"],
                "exit_code": r["exit_code"],
                "seconds": r["seconds"],
                "output_tail": _tail(r["stdout"] + (r["stderr"] if r["exit_code"] else "")),
            }
            for r in results
        ],
        **verdict,
    }


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the golden-household-check skill.")
    parser.add_argument("--ticket", required=True, help="ticket id, for example T-034")
    parser.add_argument(
        "--fiscal-year",
        type=int,
        action="append",
        default=[],
        help="fiscal year(s) the change touches (recorded only; every year is checked)",
    )
    parser.add_argument(
        "--base", default=None, help="ref the pull request targets; lists the changed files"
    )
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--count", type=int, default=COUNT)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, help="default: evidence/runs/<ticket>/golden.json")
    args = parser.parse_args(argv)
    if not _TICKET.match(args.ticket):
        parser.error(f"--ticket must look like T-034, got {args.ticket!r}")

    root: Path = args.root.resolve()
    started = _now()
    results = [run_step(step, root) for step in steps(args.seed, args.count)]
    data = report(
        args.ticket,
        sorted(set(args.fiscal_year)) if args.fiscal_year else None,
        args.base,
        changed_files(root, args.base),
        _git(root, "rev-parse", "HEAD"),
        results,
        started,
        _now(),
    )
    out: Path = args.out or root / "evidence" / "runs" / args.ticket / "golden.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    for step in data["steps"]:
        print(f"{step['name']:<20} exit {step['exit_code']}  ({step['seconds']}s)")
    py, ts, eng = data["python_golden"], data["ts_golden"], data["engine_vs_reference"]
    print(f"python golden: {py['passed']} passed, {py['failed']} failed")
    print(f"ts golden:     {ts['passed']} passed, {ts['failed']} failed")
    print(
        f"engine vs reference: {eng['agree']}/{eng['compared']} agree, {eng['disagree']} disagree"
    )
    for reason in data["stop_and_ask"]:
        print(f"STOP AND ASK: {reason}")
    for failure in data["failures"]:
        print(f"FAIL: {failure}")
    print(f"{'PASS' if data['pass'] else 'NOT PASS'}: wrote {out}")
    if data["stop_and_ask"]:
        return EXIT_STOP
    return EXIT_PASS if data["pass"] else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
