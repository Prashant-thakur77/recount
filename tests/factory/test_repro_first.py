"""Repro first: new tests of a bug or appeal PR must fail on the merge-base."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from factory import repro_first
from factory.repro_first import FAILED, NO_TESTS, PASSED, check, classify, is_test_file

BUGGY = "def half(cents):\n    return cents // 2 + 1\n"
FIXED = "def half(cents):\n    return cents // 2\n"
REPRO = "from money import half\n\n\ndef test_half_is_exact():\n    assert half(10) == 5\n"
ALREADY_GREEN = "from money import half\n\n\ndef test_half_is_an_int():\n    assert half(10) > 0\n"
BUG = {23: {"bug", "ready-for-agent"}}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str]) -> str:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "change")
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "test")
    return root


def test_a_new_test_that_fails_on_the_merge_base_passes_the_job(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    _commit(repo, {"tests/test_money.py": REPRO})  # red first
    head = _commit(repo, {"money.py": FIXED})  # then the fix
    report = check(repo, base, head, BUG)
    assert report["added_tests"] == ["tests/test_money.py"]
    assert [r["outcome"] for r in report["runs"]] == [FAILED]
    assert report["verdict"]["ok"] is True


def test_a_new_test_that_passes_on_the_merge_base_fails_the_job(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    head = _commit(repo, {"tests/test_money.py": ALREADY_GREEN, "money.py": FIXED})
    report = check(repo, base, head, BUG)
    assert [r["outcome"] for r in report["runs"]] == [PASSED]
    assert report["verdict"]["ok"] is False
    assert "none of the new tests fails" in report["verdict"]["reason"]


def test_no_new_test_fails_the_job(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY, "tests/test_old.py": ALREADY_GREEN})
    head = _commit(repo, {"money.py": FIXED, "tests/test_old.py": REPRO})  # modified, not added
    report = check(repo, base, head, {7: {"appeal"}})
    assert report["added_tests"] == [] and report["verdict"]["ok"] is False
    assert (
        "#7" in report["verdict"]["reason"] and "adds no test file" in report["verdict"]["reason"]
    )


def test_only_the_new_test_files_are_copied_to_the_merge_base(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    # The head also edits money.py; the merge-base run must still use the buggy version.
    head = _commit(repo, {"money.py": FIXED, "tests/test_money.py": REPRO})
    report = check(repo, base, head, BUG)
    assert [r["outcome"] for r in report["runs"]] == [FAILED]


def test_without_a_bug_or_appeal_ticket_the_rule_does_not_apply(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    head = _commit(repo, {"money.py": FIXED})
    for labels in ({}, {31: {"feature", "ready-for-agent"}}):
        report = check(repo, base, head, labels)
        assert report["verdict"]["ok"] is True and report["runs"] == []


def test_one_reproducing_file_is_enough(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    head = _commit(
        repo,
        {"tests/test_money.py": REPRO, "tests/test_extra.py": ALREADY_GREEN, "money.py": FIXED},
    )
    report = check(repo, base, head, BUG)
    outcomes = {r["path"]: r["outcome"] for r in report["runs"]}
    assert outcomes == {"tests/test_extra.py": PASSED, "tests/test_money.py": FAILED}
    assert report["verdict"]["ok"] is True
    text = repro_first.render_markdown(report)
    assert "`tests/test_money.py` | fails (reproduces)" in text and "**PASS**" in text


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("engine/tests/test_engine_shelter_rounding.py", True),
        ("reference/test/shelter.test.ts", True),
        ("tests/conftest.py", False),
        ("web/e2e/journey.spec.ts", False),
        ("engine/recount_engine/test_helpers.txt", False),
        ("tools/testing.py", False),
    ],
)
def test_which_files_are_tests(path: str, expected: bool) -> None:
    assert is_test_file(path) is expected


@pytest.mark.parametrize(
    ("kind", "code", "output", "expected"),
    [
        ("python", 0, "", PASSED),
        ("python", 1, "", FAILED),
        ("python", 2, "ImportError", FAILED),
        ("python", 5, "", NO_TESTS),
        ("python", 4, "usage", "error"),
        ("python", None, "timeout", "error"),
        ("vitest", 0, "", PASSED),
        ("vitest", 1, "Tests 1 failed", FAILED),
        ("vitest", 1, "No test files found, exiting with code 1", NO_TESTS),
        ("vitest", 2, "", "error"),
    ],
)
def test_classify(kind: str, code: int | None, output: str, expected: str) -> None:
    assert classify(kind, code, output) == expected


def test_the_tests_get_no_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GH_TOKEN", "secret")
    env = repro_first._env({"PYTHONPATH": "x"})
    assert "GH_TOKEN" not in env and env["PYTHONPATH"] == "x"


def test_a_new_test_with_a_non_ascii_name_is_found(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    head = _commit(repo, {"tests/test_caf\u00e9.py": REPRO, "money.py": FIXED})
    report = check(repo, base, head, BUG)
    assert report["added_tests"] == ["tests/test_caf\u00e9.py"]
    assert [r["outcome"] for r in report["runs"]] == [FAILED]


def test_a_bootstrap_verdict_says_it_is_not_independent(repo: Path) -> None:
    base = _commit(repo, {"money.py": BUGGY})
    head = _commit(repo, {"tests/test_money.py": REPRO, "money.py": FIXED})
    report = {**check(repo, base, head, BUG), "gate_source": "pr"}
    assert "not independent evidence" in repro_first.render_markdown(report)
    report["gate_source"] = "base"
    assert "Bootstrap" not in repro_first.render_markdown(report)
