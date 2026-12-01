"""Pull request facts the factory gates need, read through the `gh` CLI.

Only reads, plus one write: a persistent PR comment that is created once and then edited in
place, found again by a hidden marker in its body.
"""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any

# GitHub's closing keywords (docs: "Linking a pull request to an issue"), followed by #N.
_LINK = re.compile(
    r"(?<![\w-])(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#(\d+)\b", re.IGNORECASE
)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_FENCE = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.DOTALL | re.MULTILINE)
_INLINE_CODE = re.compile(r"`[^`\n]*`")


def linked_issues(body: str | None) -> list[int]:
    """Issue numbers the PR body closes with `Closes #N`, `Fixes #N` or `Resolves #N`.

    Text in HTML comments and code is ignored, so the PR template's placeholder and quoted
    examples never link an issue. Numbers keep their first-seen order, without duplicates.
    """
    text = _HTML_COMMENT.sub(" ", body or "")
    text = _INLINE_CODE.sub(" ", _FENCE.sub(" ", text))
    seen: list[int] = []
    for match in _LINK.finditer(text):
        number = int(match.group(1))
        if number not in seen:
            seen.append(number)
    return seen


def _gh(args: list[str], stdin: str | None = None) -> str:
    completed = subprocess.run(
        ["gh", *args], input=stdin, capture_output=True, text=True, check=False
    )
    if completed.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])} failed: {completed.stderr.strip()}")
    return completed.stdout


def pr_body(repo: str, pr: int) -> str:
    data: dict[str, Any] = json.loads(
        _gh(["pr", "view", str(pr), "--repo", repo, "--json", "body"])
    )
    return str(data.get("body") or "")


def issue_labels(repo: str, issue: int) -> set[str]:
    data: dict[str, Any] = json.loads(
        _gh(["issue", "view", str(issue), "--repo", repo, "--json", "labels"])
    )
    return {str(label["name"]) for label in data.get("labels", [])}


def linked_issue_labels(repo: str, pr: int) -> dict[int, set[str]]:
    """Each issue linked from the PR body, with its labels."""
    return {number: issue_labels(repo, number) for number in linked_issues(pr_body(repo, pr))}


def upsert_comment(
    repo: str, pr: int, marker: str, body: str, author: str = "github-actions[bot]"
) -> str:
    """Create the PR comment holding `marker`, or edit it in place if `author` already posted it.

    Returns "created" or "updated". `marker` should be an HTML comment so it stays hidden. Only
    the workflow's own comments are edited, so a person quoting the marker is never overwritten.
    """
    if marker not in body:
        body = f"{marker}\n{body}"
    pages = json.loads(
        _gh(["api", "--paginate", "--slurp", f"repos/{repo}/issues/{pr}/comments?per_page=100"])
    )
    existing = [
        comment
        for page in pages
        for comment in page
        if marker in str(comment.get("body") or "")
        and comment.get("user", {}).get("login") == author
    ]
    payload = json.dumps({"body": body})
    if existing:
        comment_id = existing[-1]["id"]
        _gh(
            ["api", "-X", "PATCH", f"repos/{repo}/issues/comments/{comment_id}", "--input", "-"],
            stdin=payload,
        )
        return "updated"
    _gh(["api", "-X", "POST", f"repos/{repo}/issues/{pr}/comments", "--input", "-"], stdin=payload)
    return "created"


def pr_author(repo: str, pr: int) -> tuple[str, bool]:
    """The PR author's login and whether GitHub marks the account as a bot."""
    data: dict[str, Any] = json.loads(
        _gh(["pr", "view", str(pr), "--repo", repo, "--json", "author"])
    )
    author = data.get("author") or {}
    return str(author.get("login") or ""), bool(author.get("is_bot"))
