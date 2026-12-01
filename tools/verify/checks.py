"""Invariant checks over the repository tree.

Each check takes the repository root and returns a list of violations. An empty list means the
check passed. Checks never modify files.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Violation:
    check: str
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        location = f"{self.path}:{self.line}" if self.line else self.path
        return f"[{self.check}] {location}: {self.message}"


Check = Callable[[Path], list[Violation]]

# Files that must define these patterns in order to check for them.
_ATTRIBUTION_EXEMPT = frozenset(
    {
        "tools/verify/checks.py",
        "tests/tools/test_verify_checks.py",
    }
)

_ATTRIBUTION_PATTERNS = (
    re.compile(r"co-authored-by\s*:", re.IGNORECASE),
    re.compile(r"generated (with|by) \[?claude", re.IGNORECASE),
)

CONSTRUCTED_DIRS = ("data/appeals", "evals/hostile")
CONSTRUCTED_MARKER = "CONSTRUCTED"

REQUIRED_AGENT_RULES = (
    "No Silent Reductions",
    "Red Before Green",
    "Cite or It Didn't Happen",
    "Two Engines, Never One PR",
    "Integer Cents",
    "No Adverse Tools",
    "Constructed Means Labelled",
)

_TEXT_SUFFIXES = frozenset(
    {
        ".md",
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".mjs",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".txt",
        ".html",
        ".css",
        ".sh",
        ".mmd",
        ".cfg",
        ".ini",
    }
)
_TEXT_NAMES = frozenset({"Makefile", "Dockerfile", ".gitignore", "CHECKSUMS"})


def tracked_files(root: Path) -> list[str]:
    """Files tracked by git, or every file under root when it is not a git checkout."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return sorted(
            str(p.relative_to(root))
            for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts
        )
    return sorted(name for name in out.decode().split("\0") if name)


def _is_text(rel: str) -> bool:
    p = Path(rel)
    return p.suffix in _TEXT_SUFFIXES or p.name in _TEXT_NAMES


def _read_lines(path: Path) -> Iterable[tuple[int, str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return enumerate(text.splitlines(), start=1)


def check_no_attribution(root: Path) -> list[Violation]:
    """No co-author trailers or "generated with" lines anywhere in tracked text files."""
    violations: list[Violation] = []
    for rel in tracked_files(root):
        if rel in _ATTRIBUTION_EXEMPT or not _is_text(rel):
            continue
        for number, line in _read_lines(root / rel):
            if any(p.search(line) for p in _ATTRIBUTION_PATTERNS):
                violations.append(
                    Violation("no-attribution", rel, number, "attribution line is not allowed")
                )
    return violations


def check_constructed_label(root: Path) -> list[Violation]:
    """Every constructed record says CONSTRUCTED on line 1 (AGENTS.md rule 7)."""
    violations: list[Violation] = []
    files = set(tracked_files(root))
    for directory in CONSTRUCTED_DIRS:
        for rel in sorted(f for f in files if f.startswith(directory + "/")):
            if not _is_text(rel) or Path(rel).name.startswith("README"):
                continue
            first = next(iter(_read_lines(root / rel)), (1, ""))[1]
            if CONSTRUCTED_MARKER not in first:
                violations.append(
                    Violation(
                        "constructed-label",
                        rel,
                        1,
                        f"line 1 must contain '{CONSTRUCTED_MARKER}'",
                    )
                )
    return violations


def check_agent_rules(root: Path) -> list[Violation]:
    """AGENTS.md keeps all seven product rules."""
    agents = root / "AGENTS.md"
    if not agents.is_file():
        return [Violation("agent-rules", "AGENTS.md", 0, "file is missing")]
    text = agents.read_text(encoding="utf-8")
    return [
        Violation("agent-rules", "AGENTS.md", 0, f"rule '{name}' is missing")
        for name in REQUIRED_AGENT_RULES
        if not re.search(rf"^#+\s*Rule \d+\.\s*{re.escape(name)}\s*$", text, re.MULTILINE)
    ]


ALL_CHECKS: dict[str, Check] = {
    "no-attribution": check_no_attribution,
    "constructed-label": check_constructed_label,
    "agent-rules": check_agent_rules,
}


def run_all(root: Path) -> dict[str, list[Violation]]:
    return {name: check(root) for name, check in ALL_CHECKS.items()}
