"""The commit-message check rejects attribution lines in a commit range."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tools.verify.commits import commit_messages, main, violations


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "maintainer@example.com")
    _git(tmp_path, "config", "user.name", "Maintainer")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "Initialize repository")
    return tmp_path


def _commit(repo: Path, message: str) -> str:
    _git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_clean_range_passes(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, "Add engine money type")
    monkeypatch.chdir(repo)
    assert main([base, head]) == 0


def test_trailer_in_body_fails(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    _commit(repo, "Add engine money type")
    head = _commit(repo, "Add allotment\n\nCo-Authored-By: Someone <s@example.com>")
    monkeypatch.chdir(repo)
    problems = violations(commit_messages(base, head))
    assert len(problems) == 1
    assert "Co-Authored-By:" in problems[0]
    assert main([base, head]) == 1


def test_generated_with_line_fails(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, "Add allotment\n\nGenerated with Claude Code")
    monkeypatch.chdir(repo)
    assert main([base, head]) == 1


def test_record_separator_in_message_cannot_hide_a_trailer(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, "Add allotment\n\n\x1eCo-Authored-By: Someone <s@example.com>")
    monkeypatch.chdir(repo)
    assert main([base, head]) == 1
