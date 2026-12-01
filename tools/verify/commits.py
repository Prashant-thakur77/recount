"""Fail when any commit message in a range carries an attribution or credit line.

python -m tools.verify.commits <base-sha> <head-sha>
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from tools.verify.attribution import attribution_match


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def commit_messages(base: str, head: str) -> list[tuple[str, str]]:
    """Each commit in base..head with its full raw message.

    Messages are read one commit at a time, so no character inside a message can be mistaken
    for a boundary between commits.
    """
    shas = _git("rev-list", f"{base}..{head}").split()
    return [(sha, _git("cat-file", "commit", sha).partition("\n\n")[2]) for sha in shas]


def violations(messages: list[tuple[str, str]]) -> list[str]:
    found: list[str] = []
    for sha, body in messages:
        for line in body.splitlines():
            match = attribution_match(line)
            if match:
                found.append(f"{sha[:12]}: attribution line not allowed: {match!r}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check commit messages for attribution lines.")
    parser.add_argument("base")
    parser.add_argument("head")
    args = parser.parse_args(argv)
    problems = violations(commit_messages(args.base, args.head))
    for problem in problems:
        print(problem)
    print(f"{len(problems)} attribution line(s) in commit messages")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
