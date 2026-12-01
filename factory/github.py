"""Pull request facts the factory gates need, read through the `gh` CLI (reads only).

    python -m factory.github context --repo owner/name --pr N --out pr.json

writes the PR's author and every issue linked from its body with that issue's labels. The CI jobs
read this file instead of holding a token while they run the pull request's own code.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# GitHub's closing keywords (docs: "Linking a pull request to an issue"), followed by #N.
_LINK = re.compile(
    r"(?<![\w-])(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#(\d+)\b", re.IGNORECASE
)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# A fenced block closes with the same character, at least as many times (CommonMark).
_FENCE = re.compile(r"^(([`~])\2{2,}).*?^\1\2*[ \t]*$", re.DOTALL | re.MULTILINE)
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


def _gh(args: list[str]) -> Any:
    completed = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])} failed: {completed.stderr.strip()}")
    return json.loads(completed.stdout)


def pr_context(repo: str, pr: int) -> dict[str, Any]:
    """The PR's author and its linked issues with their labels, as plain JSON."""
    data = _gh(["pr", "view", str(pr), "--repo", repo, "--json", "body,author"])
    author = data.get("author") or {}
    issues: dict[str, list[str]] = {}
    for number in linked_issues(data.get("body")):
        issue = _gh(["issue", "view", str(number), "--repo", repo, "--json", "labels"])
        issues[str(number)] = sorted(str(label["name"]) for label in issue.get("labels", []))
    return {
        "repo": repo,
        "pr": pr,
        "author": {"login": str(author.get("login") or ""), "is_bot": bool(author.get("is_bot"))},
        "issues": issues,
    }


def issue_labels(context: Mapping[str, Any] | None) -> dict[int, set[str]]:
    """Linked issue number -> its labels, from a `pr_context` document (empty when None)."""
    if not context:
        return {}
    return {int(number): set(labels) for number, labels in context.get("issues", {}).items()}


def read_context(path: Path | None) -> dict[str, Any] | None:
    """A saved `pr_context`, or None when there is none (no linked issue can then excuse a
    reduction, so a missing file only ever makes the gates stricter)."""
    if path is None or not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    context = sub.add_parser("context", help="write the PR's author and linked issue labels")
    context.add_argument("--repo", required=True)
    context.add_argument("--pr", type=int, required=True)
    context.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    data = pr_context(args.repo, args.pr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(data, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
