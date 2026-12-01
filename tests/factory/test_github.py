"""Issue links in a PR body, and the persistent PR comment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from factory import github
from factory.github import linked_issues


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Closes #31", [31]),
        ("closes #31.", [31]),
        ("Fixes #7 and resolves #8", [7, 8]),
        ("FIXED #12; Resolved: #13", [12, 13]),
        ("Close #1, Closed #2, Fix #3, Resolve #4", [1, 2, 3, 4]),
        ("Closes #5\nCloses #5", [5]),
        ("See #31 and issue #32", []),
        ("Closes #", []),
        ("<!-- Closes #99 -->\nCloses #3", [3]),
        ("Use `Closes #42` in the body", []),
        ("```\nFixes #42\n```\nFixes #2", [2]),
        ("````\nFixes #42\n`````\nFixes #2", [2]),
        ("~~~\nCloses #4\n~~~~\nCloses #5", [5]),
        ("``Closes #6`` and Closes #7", [7]),
        ("  ```\n  Fixes #8\n  ```\nFixes #9", [9]),
        ("prefixes #4 and suffix-fixes #5", []),
        ("", []),
        (None, []),
    ],
)
def test_linked_issues(body: str | None, expected: list[int]) -> None:
    assert linked_issues(body) == expected


def test_the_pull_request_template_links_nothing() -> None:
    root = Path(__file__).resolve().parents[2]
    template = (root / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    assert linked_issues(template) == []


def test_pr_context_reads_author_and_linked_issue_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    answers: dict[str, Any] = {
        "pr": {"body": "Closes #31\n<!-- Closes #1 -->", "author": {"login": "a", "is_bot": True}},
        "31": {"labels": [{"name": "ready-for-agent"}, {"name": "feature"}]},
    }
    calls: list[list[str]] = []

    def fake(args: list[str]) -> Any:
        calls.append(args)
        return answers["pr" if args[0] == "pr" else args[2]]

    monkeypatch.setattr(github, "_gh", fake)
    context = github.pr_context("o/r", 5)
    assert context == {
        "repo": "o/r",
        "pr": 5,
        "author": {"login": "a", "is_bot": True},
        "issues": {"31": ["feature", "ready-for-agent"]},
    }
    assert github.issue_labels(context) == {31: {"feature", "ready-for-agent"}}
    assert github.issue_labels(None) == {}
    assert len(calls) == 2  # the commented-out #1 is never looked up


def test_the_event_payload_gives_links_but_no_labels(tmp_path: Path) -> None:
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps(
            {
                "repository": {"full_name": "o/r"},
                "pull_request": {
                    "number": 36,
                    "body": "Closes #31",
                    "user": {"login": "someone", "type": "User"},
                },
            }
        ),
        encoding="utf-8",
    )
    context = github.event_context(event)
    assert context["pr"] == 36 and context["issues"] == {"31": []}
    assert context["labels_known"] is False
    assert github.issue_labels(context) == {31: set()}
