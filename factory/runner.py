"""The factory runner: polls `ready-for-agent` issues and runs the coding agent headless.

    python -m factory.runner --dry-run --once   # show what it would do, change nothing
    python -m factory.runner --once             # claim and work one issue, then exit
    python -m factory.runner                    # poll every --interval seconds

SPEC 8.3. Each poll:

1. lists open issues labelled `ready-for-agent` (oldest first) and skips any labelled
   `agent-working` or `needs-human`, or with an open pull request;
2. claims the first eligible issue (adds `agent-working`);
3. creates a git worktree on a new branch `t/<issue>-<slug>` from the base branch;
4. runs `claude -p` in that worktree with `factory/prompts/implement.md`, or `fix_appeal.md`
   for `appeal` and `bug` issues, with the issue appended;
5. counts the run as done only when an open pull request exists for the branch. A failed or
   stalled run is retried; after RETRY_LIMIT runs the issue gets `needs-human` and a comment
   naming the blocker.

The runner never merges. Every command goes through `Shell.run`, which refuses a merge (and a
push to the default branch) before anything executes; the agent is also denied those tools.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "factory" / "prompts"

READY = "ready-for-agent"
WORKING = "agent-working"
NEEDS_HUMAN = "needs-human"
SKIP_LABELS = frozenset({WORKING, NEEDS_HUMAN})
FIX_LABELS = frozenset({"appeal", "bug"})

# SPEC 8.3 step 4: "Retry limit: 2 loops." The agent gets at most two runs per claim; after the
# second failed or stalled run the issue goes to a human.
RETRY_LIMIT = 2
AGENT_TIMEOUT_SECONDS = 3600
POLL_SECONDS = 300
OUTPUT_TAIL = 1500

# Tools the headless agent may use without a prompt, and tools it may never use. The deny list
# wins over the allow list, so `git *` never covers `git merge`.
AGENT_ALLOWED_TOOLS = (
    "Read",
    "Edit",
    "Write",
    "Glob",
    "Grep",
    "Skill",
    "Bash(make *)",
    "Bash(uv *)",
    "Bash(npx *)",
    "Bash(npm *)",
    "Bash(git *)",
    "Bash(gh *)",
    "Bash(qodo *)",
    "Bash(ls *)",
    "Bash(cat *)",
)
AGENT_DENIED_TOOLS = (
    "Bash(gh pr merge *)",
    "Bash(git merge *)",
    "Bash(git pull *)",
    "Bash(git push * main*)",
    "Bash(git push * master*)",
    "Bash(gh api *merge*)",
)

_CLOSES = r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#{number}\b"
_STOPWORDS = frozenset({"a", "an", "and", "the", "of", "for", "to", "in", "on", "with"})


class MergeRefused(RuntimeError):
    """Raised before running any command that would merge or push to the default branch."""


_VALUE_OPTIONS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "-R", "--repo"})


def _subcommands(args: Sequence[str]) -> list[str]:
    """The positional words of a command line, skipping options and their values."""
    words: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in _VALUE_OPTIONS:
            skip = True
        elif not arg.startswith("-"):
            words.append(arg)
    return words


def refuse_merge(cmd: Sequence[str]) -> None:
    """The runner's no-merge guard. Called for every command before it runs."""
    words = [str(word) for word in cmd]
    if not words:
        return
    program, args = Path(words[0]).name, words[1:]
    sub = _subcommands(args)
    line = " ".join(words)
    if program == "git" and sub[:1] and sub[0] in {"merge", "pull"}:
        raise MergeRefused(f"the runner never merges: {line}")
    if program == "git" and sub[:1] == ["push"]:
        targets = {ref.split(":")[-1].removeprefix("refs/heads/") for ref in sub[1:]}
        if targets & {"main", "master"}:
            raise MergeRefused(f"the runner never pushes to the default branch: {line}")
    if program == "gh" and sub[:2] == ["pr", "merge"]:
        raise MergeRefused(f"the runner never merges: {line}")
    if program == "gh" and sub[:1] == ["api"] and any("merge" in a.lower() for a in args):
        raise MergeRefused(f"the runner never merges: {line}")


@dataclass(frozen=True)
class Issue:
    number: int
    title: str
    body: str
    labels: frozenset[str]
    url: str

    @classmethod
    def from_gh(cls, data: dict[str, Any]) -> Issue:
        return cls(
            number=int(data["number"]),
            title=str(data.get("title", "")),
            body=str(data.get("body") or ""),
            labels=frozenset(str(label["name"]) for label in data.get("labels", [])),
            url=str(data.get("url", "")),
        )


@dataclass(frozen=True)
class Decision:
    issue: Issue
    skip_reason: str | None


class Shell:
    """Runs commands. The only place in the runner that calls subprocess."""

    def run(
        self,
        cmd: Sequence[str],
        *,
        cwd: Path | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        refuse_merge(cmd)
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        return subprocess.run(
            list(cmd),
            cwd=cwd,
            input=stdin,
            timeout=timeout,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )


def slug(title: str, words: int = 4, length: int = 40) -> str:
    """`T-021 Hash-chained ledger and verify` -> `hash-chained-ledger-verify`."""
    text = re.sub(r"^T-\d+[A-Za-z0-9-]*\s+", "", title.strip())
    tokens = [t for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower()) if t]
    kept = [t for t in tokens if t not in _STOPWORDS][:words] or ["ticket"]
    return "-".join(kept)[:length].strip("-")


def branch_for(issue: Issue) -> str:
    return f"t/{issue.number}-{slug(issue.title)}"


def prompt_file(issue: Issue) -> Path:
    name = "fix_appeal.md" if issue.labels & FIX_LABELS else "implement.md"
    return PROMPTS / name


def has_open_pr(issue: Issue, prs: list[dict[str, Any]]) -> int | None:
    """The number of an open pull request for this issue, if any."""
    closes = re.compile(_CLOSES.format(number=issue.number), re.IGNORECASE)
    for pr in prs:
        refs = {int(ref["number"]) for ref in pr.get("closingIssuesReferences") or []}
        if (
            str(pr.get("headRefName", "")).startswith(f"t/{issue.number}-")
            or issue.number in refs
            or closes.search(str(pr.get("body") or ""))
        ):
            return int(pr["number"])
    return None


def decide(issues: list[Issue], prs: list[dict[str, Any]]) -> list[Decision]:
    """Every ready issue, oldest first, with the reason it is skipped (None = eligible)."""
    decisions = []
    for issue in sorted(issues, key=lambda i: i.number):
        reason = None
        blocking = sorted(issue.labels & SKIP_LABELS)
        if READY not in issue.labels:
            reason = f"not labelled {READY}"
        elif blocking:
            reason = f"labelled {', '.join(blocking)}"
        elif (pr := has_open_pr(issue, prs)) is not None:
            reason = f"open pull request #{pr}"
        decisions.append(Decision(issue, reason))
    return decisions


def build_prompt(issue: Issue, branch: str, base: str, attempt: int, last_error: str) -> str:
    template = prompt_file(issue).read_text(encoding="utf-8")
    labels = ", ".join(sorted(issue.labels))
    retry = ""
    if attempt > 1:
        retry = (
            f"\n## Retry\n\nThis is run {attempt} of {RETRY_LIMIT}. The previous run did not "
            f"finish: {last_error}\nContinue from the current state of the worktree.\n"
        )
    return (
        f"{template.rstrip()}\n\n---\n\n# Ticket\n\n"
        f"- Issue: #{issue.number} {issue.title}\n"
        f"- URL: {issue.url}\n"
        f"- Labels: {labels}\n"
        f"- Branch (already checked out in this worktree): `{branch}`\n"
        f"- Pull request base: `{base}`\n"
        f"{retry}\n## Issue body\n\n{issue.body.strip()}\n"
    )


def agent_command() -> list[str]:
    return [
        "claude",
        "-p",
        "--output-format",
        "json",
        "--permission-mode",
        "acceptEdits",
        "--allowedTools",
        *AGENT_ALLOWED_TOOLS,
        "--disallowedTools",
        *AGENT_DENIED_TOOLS,
    ]


def _tail(text: str) -> str:
    return text.strip()[-OUTPUT_TAIL:]


class Runner:
    def __init__(
        self,
        repo: str,
        root: Path,
        worktrees: Path,
        base: str,
        dry_run: bool,
        shell: Shell | None = None,
        log: Callable[[str], None] = print,
        agent_timeout: float = AGENT_TIMEOUT_SECONDS,
    ) -> None:
        self.repo = repo
        self.root = root
        self.worktrees = worktrees
        self.base = base
        self.dry_run = dry_run
        self.shell = shell or Shell()
        self.log = log
        self.agent_timeout = agent_timeout

    def show(self, text: str | Path) -> str:
        """Paths in log lines relative to the checkout, so saved output names no home folder."""
        return str(text).replace(f"{self.root.parent}{os.sep}", f"..{os.sep}")

    # Read-only commands run even in a dry run.
    def _read_json(self, cmd: list[str]) -> Any:
        done = self.shell.run(cmd, cwd=self.root)
        if done.returncode != 0:
            raise RuntimeError(f"{' '.join(cmd)} failed: {_tail(done.stderr)}")
        return json.loads(done.stdout or "null")

    # Commands with side effects: printed, not run, in a dry run.
    def _act(
        self,
        cmd: list[str],
        *,
        cwd: Path | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str] | None:
        refuse_merge(cmd)
        if self.dry_run:
            where = f"  (in {self.show(cwd)})" if cwd else ""
            self.log(f"  would run: {self.show(' '.join(cmd))}{where}")
            return None
        done = self.shell.run(cmd, cwd=cwd or self.root, stdin=stdin, timeout=timeout)
        if done.returncode != 0 and cmd[0] != "claude":
            raise RuntimeError(f"{' '.join(cmd)} failed: {_tail(done.stderr)}")
        return done

    def ready_issues(self) -> list[Issue]:
        data = self._read_json(
            [
                "gh", "issue", "list", "--repo", self.repo, "--state", "open",
                "--label", READY, "--limit", "200",
                "--json", "number,title,body,labels,url",
            ]
        )  # fmt: skip
        return [Issue.from_gh(item) for item in data or []]

    def open_prs(self) -> list[dict[str, Any]]:
        data = self._read_json(
            [
                "gh", "pr", "list", "--repo", self.repo, "--state", "open", "--limit", "200",
                "--json", "number,headRefName,body,closingIssuesReferences",
            ]
        )  # fmt: skip
        return list(data or [])

    def pr_for_branch(self, branch: str) -> int | None:
        data = self._read_json(
            [
                "gh", "pr", "list", "--repo", self.repo, "--state", "open",
                "--head", branch, "--json", "number",
            ]
        )  # fmt: skip
        return int(data[0]["number"]) if data else None

    def poll(self) -> int:
        """One poll. Returns the issue number worked on, or 0 when nothing was eligible."""
        prefix = "DRY RUN: " if self.dry_run else ""
        decisions = decide(self.ready_issues(), self.open_prs())
        self.log(f"{prefix}{len(decisions)} open issue(s) labelled {READY} in {self.repo}")
        for d in decisions:
            status = f"skip ({d.skip_reason})" if d.skip_reason else "eligible"
            self.log(f"  #{d.issue.number} {d.issue.title}: {status}")
        chosen = next((d.issue for d in decisions if d.skip_reason is None), None)
        if chosen is None:
            self.log(f"{prefix}nothing to do")
            return 0
        self.work(chosen)
        return chosen.number

    def work(self, issue: Issue) -> bool:
        """Claim the issue and run the agent. Never raises once the issue is claimed."""
        branch = branch_for(issue)
        path = self.worktrees / f"{self.root.name}-{issue.number}-{slug(issue.title)}"
        prompt = prompt_file(issue)
        prefix = "DRY RUN: would work" if self.dry_run else "working"
        self.log(f"{prefix} #{issue.number} on {branch} with {prompt.relative_to(ROOT)}")
        self._act(["gh", "issue", "edit", str(issue.number), "--repo", self.repo,
                   "--add-label", WORKING])  # fmt: skip
        try:
            self.prepare_worktree(branch, path)
        except RuntimeError as exc:
            self.escalate(issue, branch, path, f"could not prepare the worktree: {exc}", runs=0)
            return False

        last_error = ""
        for attempt in range(1, RETRY_LIMIT + 1):
            text = build_prompt(issue, branch, self.base, attempt, last_error)
            if self.dry_run:
                self.log(f"  would run the agent (run {attempt} of up to {RETRY_LIMIT}), "
                         f"prompt of {len(text)} characters on stdin:")  # fmt: skip
                self._act(agent_command(), cwd=path)
                self.log("  would then require an open pull request from the branch")
                self.log(f"  after {RETRY_LIMIT} failed runs: would add {NEEDS_HUMAN} and comment")
                return True
            try:
                last_error = self.run_agent(text, path, branch)
            except RuntimeError as exc:
                last_error = str(exc)
            if not last_error:
                self.log(f"  #{issue.number}: pull request open from {branch}")
                return True
            self.log(f"  run {attempt} of {RETRY_LIMIT} did not finish: {last_error}")
        self.escalate(issue, branch, path, last_error, runs=RETRY_LIMIT)
        return False

    def prepare_worktree(self, branch: str, path: Path) -> None:
        self._act(["git", "fetch", "origin", self.base])
        if path.exists():
            self.log(f"  reusing worktree {self.show(path)}")
            return
        self._act(["git", "worktree", "add", "-b", branch, str(path), f"origin/{self.base}"])

    def run_agent(self, prompt: str, path: Path, branch: str) -> str:
        """Run the agent once. Returns "" on success, else the blocker."""
        try:
            done = self._act(agent_command(), cwd=path, stdin=prompt, timeout=self.agent_timeout)
        except subprocess.TimeoutExpired:
            return f"stalled: no result after {int(self.agent_timeout)} seconds"
        assert done is not None
        if done.returncode != 0:
            return f"agent exited {done.returncode}: {_tail(done.stderr or done.stdout)}"
        try:
            result = json.loads(done.stdout)
        except json.JSONDecodeError:
            result = {}
        if isinstance(result, dict) and result.get("is_error"):
            return f"agent reported an error: {_tail(str(result.get('result', '')))}"
        if self.pr_for_branch(branch) is None:
            summary = result.get("result", "") if isinstance(result, dict) else ""
            return f"the agent finished without an open pull request from {branch}. " + _tail(
                str(summary)
            )
        return ""

    def escalate(self, issue: Issue, branch: str, path: Path, blocker: str, runs: int) -> None:
        body = (
            f"**NOT DONE**: the factory runner stopped after {runs} agent run(s).\n\n"
            f"Blocker: {blocker}\n\n"
            f"Branch: `{branch}`. Worktree on the runner host: `{path.name}`.\n"
            f"Label `{NEEDS_HUMAN}` added; the runner will skip this issue until a person "
            "removes it."
        )
        self._act(["gh", "issue", "edit", str(issue.number), "--repo", self.repo,
                   "--add-label", NEEDS_HUMAN, "--remove-label", WORKING])  # fmt: skip
        self._act(["gh", "issue", "comment", str(issue.number), "--repo", self.repo,
                   "--body-file", "-"], stdin=body)  # fmt: skip
        self.log(f"  #{issue.number}: {NEEDS_HUMAN} added and the blocker commented")


def detect_repo(shell: Shell, root: Path) -> str:
    done = shell.run(
        ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], cwd=root
    )
    if done.returncode != 0 or not done.stdout.strip():
        raise SystemExit(f"cannot detect the repository; pass --repo ({_tail(done.stderr)})")
    return done.stdout.strip()


def main(argv: list[str] | None = None, shell: Shell | None = None) -> int:
    parser = argparse.ArgumentParser(description="Poll ready-for-agent issues and run the agent.")
    parser.add_argument("--repo", help="owner/name (default: the repository of this checkout)")
    parser.add_argument("--base", default="main", help="branch new work starts from (default main)")
    parser.add_argument("--root", type=Path, default=ROOT, help="the main checkout")
    parser.add_argument("--worktrees", type=Path, help="where worktrees go (default: beside root)")
    parser.add_argument(
        "--dry-run", action="store_true", help="print what would happen; no changes"
    )
    parser.add_argument("--once", action="store_true", help="run one poll, then exit")
    parser.add_argument("--interval", type=int, default=POLL_SECONDS, help="seconds between polls")
    parser.add_argument("--agent-timeout", type=int, default=AGENT_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)

    shell = shell or Shell()
    root: Path = args.root.resolve()
    repo = args.repo or detect_repo(shell, root)
    runner = Runner(
        repo=repo,
        root=root,
        worktrees=(args.worktrees or root.parent).resolve(),
        base=args.base,
        dry_run=args.dry_run,
        shell=shell,
        agent_timeout=args.agent_timeout,
    )
    while True:
        runner.poll()
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
