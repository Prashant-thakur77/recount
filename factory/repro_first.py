"""Repro first: a fix PR's new tests must fail on the merge-base (AGENTS.md rule 2, SPEC 8.7).

    python -m factory.repro_first --base <merge-base> --head <commit> [--pr-context pr.json]
        [--out repro.json] [--markdown repro.md]

Applies when an issue linked from the PR body carries the label `appeal` or `bug`. The test files
the PR adds (`git diff --diff-filter=A`: `test_*.py` and `*.test.ts`) are copied, alone, into a
copy of the merge-base tree and run there: pytest for Python, vitest for TypeScript. The job fails
when the PR adds no test files, or when none of them fails on the merge-base. A fix without a
failing reproduction is a claim, not evidence.

The merge-base tree is extracted with `git archive`, so the repository and its worktrees are never
touched. Python tests import the merge-base's own packages (its root and `engine/` come first on
`PYTHONPATH`). The tests are the PR's code: they run with no tokens in their environment.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPRO_LABELS = frozenset({"appeal", "bug"})
TIMEOUT_SECONDS = 900
_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "CI")

# Outcomes of one new test file on the merge-base.
FAILED = "failed"  # the reproduction: what the rule asks for
PASSED = "passed"
NO_TESTS = "no tests"
ERROR = "error"


def is_test_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return (name.startswith("test_") and name.endswith(".py")) or name.endswith(".test.ts")


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def added_tests(repo: Path, merge_base: str, head: str) -> list[str]:
    """Test files that exist at `head` and not at `merge_base`."""
    # -z: NUL-separated and never quoted, so a non-ASCII name is the name itself.
    out = _git(
        repo, "diff", "-z", "--no-renames", "--name-only", "--diff-filter=A", merge_base, head
    )
    return sorted(p for p in out.decode("utf-8").split("\0") if p and is_test_file(p))


def repro_issues(labels: Mapping[int, set[str]]) -> list[int]:
    """Linked issues that make the rule apply."""
    return sorted(n for n, names in labels.items() if names & REPRO_LABELS)


@dataclass(frozen=True)
class TestRun:
    path: str
    outcome: str
    returncode: int | None
    command: str
    output: str


def extract_tree(repo: Path, commit: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest.parent / f"{dest.name}.tar"
    archive.write_bytes(_git(repo, "archive", "--format=tar", commit))
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    archive.unlink()


def copy_tests(repo: Path, head: str, tests: Iterable[str], dest: Path) -> None:
    """Write each new test file, as it is at `head`, into the merge-base tree."""
    for path in tests:
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_git(repo, "show", f"{head}:{path}"))


def _env(extra: Mapping[str, str]) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in _ENV_KEEP}
    env.update(extra)
    return env


def _package_dir(tree: Path, test: str) -> Path | None:
    """The nearest directory above the test that has a package.json."""
    for parent in (tree / test).parents:
        if parent == tree.parent:
            break
        if (parent / "package.json").is_file():
            return parent
    return None


def _node_modules(package: Path, node_modules_from: Path | None) -> None:
    if (package / "node_modules").exists():
        return
    if node_modules_from is not None and node_modules_from.is_dir():
        (package / "node_modules").symlink_to(node_modules_from.resolve())
        return
    npm = shutil.which("npm") or "npm"
    subprocess.run(
        [npm, "ci", "--no-audit", "--no-fund"],
        cwd=package,
        check=True,
        capture_output=True,
        env=_env({}),
        timeout=TIMEOUT_SECONDS,
    )


def classify(kind: str, returncode: int | None, output: str) -> str:
    """Map a runner's exit code to an outcome.

    pytest: 0 passed, 1 tests failed, 2 collection or import errors (the test cannot run against
    the merge-base code, which also reproduces), 5 nothing collected, anything else an error.
    vitest: 0 passed, 1 failed unless it found no test file.
    """
    if returncode is None:
        return ERROR
    if kind == "python":
        return {0: PASSED, 1: FAILED, 2: FAILED, 5: NO_TESTS}.get(returncode, ERROR)
    if returncode == 0:
        return PASSED
    if "No test files found" in output:
        return NO_TESTS
    return FAILED if returncode == 1 else ERROR


def run_test(tree: Path, test: str, node_modules_from: Path | None = None) -> TestRun:
    """Run one new test file inside the merge-base tree."""
    if test.endswith(".py"):
        kind = "python"
        cwd = tree
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test]
        paths = [str(tree), str(tree / "engine")]
        env = _env({"PYTHONPATH": os.pathsep.join(paths), "PYTHONDONTWRITEBYTECODE": "1"})
    else:
        kind = "vitest"
        package = _package_dir(tree, test)
        if package is None:
            return TestRun(test, ERROR, None, "", "no package.json above the test file")
        try:
            _node_modules(package, node_modules_from)
        except (OSError, subprocess.SubprocessError) as exc:
            return TestRun(test, ERROR, None, "npm ci", str(exc)[-2000:])
        cwd = package
        npx = shutil.which("npx") or "npx"
        command = [npx, "vitest", "run", (tree / test).relative_to(package).as_posix()]
        env = _env({})
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return TestRun(test, ERROR, None, " ".join(command), str(exc)[-2000:])
    output = (done.stdout + done.stderr)[-3000:]
    shown = " ".join([PurePosixPath(command[0]).name, *command[1:]])
    return TestRun(test, classify(kind, done.returncode, output), done.returncode, shown, output)


def verdict(applies: list[int], tests: list[str], runs: list[TestRun]) -> dict[str, Any]:
    if not applies:
        return {"ok": True, "reason": "no linked issue is labelled appeal or bug, so not required"}
    issues = ", ".join(f"#{n}" for n in applies)
    if not tests:
        return {
            "ok": False,
            "reason": f"{issues} is a bug or appeal ticket, but the PR adds no test file "
            "(test_*.py or *.test.ts) to reproduce it",
        }
    red = [r.path for r in runs if r.outcome == FAILED]
    if not red:
        return {
            "ok": False,
            "reason": "none of the new tests fails on the merge-base, so nothing shows the bug "
            "existed before the fix",
        }
    return {"ok": True, "reason": f"{len(red)} new test file(s) fail on the merge-base"}


def check(
    repo: Path,
    merge_base: str,
    head: str,
    labels: Mapping[int, set[str]],
    node_modules_from: Path | None = None,
) -> dict[str, Any]:
    merge_base, head = (
        _git(repo, "rev-parse", f"{r}^{{commit}}").decode().strip() for r in (merge_base, head)
    )
    applies = repro_issues(labels)
    tests = added_tests(repo, merge_base, head) if applies else []
    runs: list[TestRun] = []
    if tests:
        with tempfile.TemporaryDirectory(prefix="recount-repro-") as tmp:
            tree = Path(tmp) / "merge-base"
            extract_tree(repo, merge_base, tree)
            copy_tests(repo, head, tests, tree)
            runs = [run_test(tree, test, node_modules_from) for test in tests]
    return {
        "merge_base": merge_base,
        "head": head,
        "repro_issues": applies,
        "added_tests": tests,
        "runs": [asdict(r) for r in runs],
        "verdict": verdict(applies, tests, runs),
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    v = report["verdict"]
    lines = [
        f"### Repro first · merge-base `{report['merge_base'][:10]}` → head "
        f"`{report['head'][:10]}`",
        "",
        f"**{'PASS' if v['ok'] else 'FAIL'}**: {v['reason']}.",
    ]
    if report.get("gate_source") == "pr":
        lines += [
            "",
            "**Bootstrap:** the base has no repro-first gate yet, so this verdict comes from the "
            "PR's own copy of it and is not independent evidence. A person must check the red "
            "run by hand, as before T-026.",
        ]
    if report["runs"]:
        lines += ["", "| New test file | On the merge-base |", "|---|---|"]
        for run in report["runs"]:
            mark = "fails (reproduces)" if run["outcome"] == FAILED else run["outcome"]
            lines.append(f"| `{run['path']}` | {mark} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    from factory.github import issue_labels, read_context

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the PR's merge-base commit")
    parser.add_argument("--head", required=True, help="the PR's head commit")
    parser.add_argument("--pr-context", type=Path, help="factory.github context JSON")
    parser.add_argument(
        "--node-modules-from", type=Path, help="reuse this node_modules for TypeScript tests"
    )
    parser.add_argument(
        "--gate-source",
        choices=["base", "pr"],
        default="base",
        help="where this gate's code came from; 'pr' is the one-time bootstrap",
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args(argv)

    labels = issue_labels(read_context(args.pr_context))
    report = check(ROOT, args.base, args.head, labels, args.node_modules_from)
    report["gate_source"] = args.gate_source
    markdown = render_markdown(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown, encoding="utf-8")
    print(markdown)
    for run in report["runs"]:
        print(f"--- {run['path']}: {run['outcome']} (exit {run['returncode']})\n{run['output']}")
    return 0 if report["verdict"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
