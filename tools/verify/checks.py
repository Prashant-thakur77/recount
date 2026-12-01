"""Invariant checks over the repository tree.

Each check takes the repository root and returns a list of violations. An empty list means the
check passed. Checks never modify files.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tools.verify.attribution import attribution_match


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

# These files must spell out the patterns they detect, so the scan skips them.
ATTRIBUTION_EXEMPT = frozenset(
    {
        "tools/verify/attribution.py",
        "tests/tools/test_verify_checks.py",
        "tests/tools/test_verify_commits.py",
    }
)

CONSTRUCTED_DIRS = ("data/appeals", "evals/hostile")
CONSTRUCTED_MARKER = "CONSTRUCTED"
# Line 1 must open with the marker as a word, optionally after Markdown or comment punctuation.
_CONSTRUCTED_LINE = re.compile(rf"^[\s#>*_/<!-]*{CONSTRUCTED_MARKER}\b")

REQUIRED_AGENT_RULES = (
    "No Silent Reductions",
    "Red Before Green",
    "Cite or It Didn't Happen",
    "Two Engines, Never One PR",
    "Integer Cents",
    "No Adverse Tools",
    "Constructed Means Labelled",
)
RULE_PARTS = ("Where", "Rule", "Why")

_BINARY_SNIFF_BYTES = 8192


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
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts
        )
    return sorted(name for name in out.decode().split("\0") if name)


class UnreadableFile(Exception):
    pass


def read_text_lines(path: Path) -> list[str] | None:
    """Lines of a text file; None for a symlink or a binary file.

    A tracked symlink is skipped: git stores only its target path, and the target is scanned
    as its own tracked file. A file is binary when it contains a NUL byte anywhere. Any other
    file that cannot be read as UTF-8 raises UnreadableFile.
    """
    if path.is_symlink():
        return None
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise UnreadableFile(str(exc)) from exc
    if b"\0" in data[:_BINARY_SNIFF_BYTES]:
        return None
    try:
        return data.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        if b"\0" in data:
            return None
        raise UnreadableFile(f"not valid UTF-8: {exc}") from exc


def check_no_attribution(root: Path) -> list[Violation]:
    """No co-author trailers, "generated with" credits or credit lines in any tracked file."""
    violations: list[Violation] = []
    for rel in tracked_files(root):
        if rel in ATTRIBUTION_EXEMPT:
            continue
        try:
            lines = read_text_lines(root / rel)
        except UnreadableFile as exc:
            violations.append(Violation("no-attribution", rel, 0, f"cannot be scanned: {exc}"))
            continue
        for number, line in enumerate(lines or [], start=1):
            match = attribution_match(line)
            if match:
                violations.append(
                    Violation("no-attribution", rel, number, f"attribution line: {match!r}")
                )
    return violations


def check_constructed_label(root: Path) -> list[Violation]:
    """Every constructed record opens with CONSTRUCTED on line 1 (AGENTS.md rule 7)."""
    violations: list[Violation] = []
    files = tracked_files(root)
    for directory in CONSTRUCTED_DIRS:
        for rel in (f for f in files if f.startswith(directory + "/")):
            if Path(rel).name.startswith("README"):
                continue
            try:
                lines = read_text_lines(root / rel)
            except UnreadableFile as exc:
                violations.append(Violation("constructed-label", rel, 0, f"unreadable: {exc}"))
                continue
            first = (lines or [""])[0] if lines is not None else ""
            if not _CONSTRUCTED_LINE.match(first):
                violations.append(
                    Violation(
                        "constructed-label", rel, 1, f"line 1 must open with '{CONSTRUCTED_MARKER}'"
                    )
                )
    return violations


def _rule_sections(text: str) -> dict[str, str]:
    """Map each '### Rule N. Name' heading to the text up to the next heading."""
    sections: dict[str, str] = {}
    matches = list(re.finditer(r"^#+\s*Rule \d+\.\s*(.+?)\s*$", text, re.MULTILINE))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        following = re.search(r"^#", text[match.end() : end], re.MULTILINE)
        stop = match.end() + following.start() if following else end
        sections[match.group(1)] = text[match.end() : stop]
    return sections


def check_agent_rules(root: Path) -> list[Violation]:
    """AGENTS.md keeps all seven product rules, each with a non-empty Where, Rule and Why."""
    agents = root / "AGENTS.md"
    if not agents.is_file():
        return [Violation("agent-rules", "AGENTS.md", 0, "file is missing")]
    sections = _rule_sections(agents.read_text(encoding="utf-8"))
    violations: list[Violation] = []
    for name in REQUIRED_AGENT_RULES:
        body = sections.get(name)
        if body is None:
            violations.append(Violation("agent-rules", "AGENTS.md", 0, f"rule '{name}' is missing"))
            continue
        for part in RULE_PARTS:
            if not re.search(rf"\*\*{part}:\*\*[ \t]*\S", body):
                violations.append(
                    Violation("agent-rules", "AGENTS.md", 0, f"rule '{name}' has no {part}")
                )
    return violations
