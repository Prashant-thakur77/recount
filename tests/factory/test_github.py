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


class FakeGh:
    def __init__(self, comments: list[dict[str, Any]]) -> None:
        self.comments = comments
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        self.calls.append((args, stdin))
        if args[:2] == ["api", "--paginate"]:
            return json.dumps([self.comments])
        return "{}"


def _comment(cid: int, login: str, body: str) -> dict[str, Any]:
    return {"id": cid, "user": {"login": login}, "body": body}


def test_a_new_comment_is_created_with_the_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeGh([_comment(1, "someone", "hello")])
    monkeypatch.setattr(github, "_gh", fake)
    assert github.upsert_comment("o/r", 5, "<!-- m -->", "report") == "created"
    args, stdin = fake.calls[-1]
    assert args[:3] == ["api", "-X", "POST"] and args[3] == "repos/o/r/issues/5/comments"
    assert json.loads(stdin or "")["body"] == "<!-- m -->\nreport"


def test_the_workflows_own_comment_is_edited_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeGh(
        [
            _comment(1, "a-person", "quoting <!-- m --> here"),
            _comment(2, "github-actions[bot]", "<!-- m -->\nold"),
        ]
    )
    monkeypatch.setattr(github, "_gh", fake)
    assert github.upsert_comment("o/r", 5, "<!-- m -->", "<!-- m -->\nnew") == "updated"
    args, stdin = fake.calls[-1]
    assert args[:4] == ["api", "-X", "PATCH", "repos/o/r/issues/comments/2"]
    assert json.loads(stdin or "")["body"] == "<!-- m -->\nnew"


def test_a_persons_comment_with_the_marker_is_never_edited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeGh([_comment(1, "a-person", "<!-- m -->")])
    monkeypatch.setattr(github, "_gh", fake)
    assert github.upsert_comment("o/r", 5, "<!-- m -->", "x") == "created"
