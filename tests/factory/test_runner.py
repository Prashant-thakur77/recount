"""factory.runner with gh, git and claude mocked: selection, claim, retries, dry run, no merge."""

from __future__ import annotations

import ast
import itertools
import json
import os
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from factory import runner
from factory.runner import (
    NEEDS_HUMAN,
    READY,
    RETRY_LIMIT,
    WORKING,
    Issue,
    MergeRefused,
    Runner,
    refuse_merge,
)

REPO = "owner/recount"


def gh_issue(
    number: int,
    title: str,
    *labels: str,
    body: str = "### Acceptance criteria\n1. x",
    author: str = "owner",
) -> dict[str, Any]:
    return {
        "number": number,
        "title": title,
        "body": body,
        "labels": [{"name": name} for name in (READY, *labels)],
        "url": f"https://github.com/{REPO}/issues/{number}",
        "author": {"login": author},
    }


class FakeShell(runner.Shell):
    """Answers gh, git and claude from canned data and records every call."""

    def __init__(
        self,
        issues: list[dict[str, Any]],
        prs: list[dict[str, Any]] | None = None,
        agent: list[tuple[int, str] | type[BaseException]] | None = None,
        pr_after_run: int | None = None,
        fail: str | tuple[str, ...] | None = None,
        branch_exists: bool = False,
        labels_after: list[str] | None = None,
        worktree_head: str = "",
        fork_pr: int | None = None,
        edits: dict[int, dict[str, Any]] | None = None,
    ) -> None:
        self.fork_pr = fork_pr
        self.edits = edits or {}
        self.branch_exists = branch_exists
        self.labels_after = labels_after or []
        self.worktree_head = worktree_head
        self.envs: list[dict[str, str] | None] = []
        self.issues = issues
        self.prs = prs or []
        self.agent = list(agent or [])
        self.pr_after_run = pr_after_run
        self.fail = fail
        self.calls: list[list[str]] = []
        self.stdin: list[str | None] = []
        self.agent_runs = 0

    def run(
        self,
        cmd: Sequence[str],
        *,
        cwd: Path | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        refuse_merge(cmd)  # the same guard the real Shell applies
        words = list(cmd)
        self.calls.append(words)
        self.stdin.append(stdin)
        self.envs.append(env)
        line = " ".join(words)
        if self.fail and line.startswith(self.fail):
            return subprocess.CompletedProcess(words, 1, "", "boom")
        if line.startswith("gh issue list"):
            return subprocess.CompletedProcess(words, 0, json.dumps(self.issues), "")
        if line.startswith("gh api graphql"):
            number = int(next(w for w in words if w.startswith("number="))[len("number=") :])
            fields: dict[str, Any] = {"lastEditedAt": None, "editor": None}
            fields["timelineItems"] = {"nodes": []}
            fields.update(self.edits.get(number, {}))
            answer = {"data": {"repository": {"issue": fields}}}
            return subprocess.CompletedProcess(words, 0, json.dumps(answer), "")
        if line.startswith("gh pr list") and "--head" in words:
            done = self.pr_after_run is not None and self.agent_runs > 0
            own = {"login": REPO.split("/")[0]}
            out = [{"number": self.pr_after_run, "headRepositoryOwner": own}] if done else []
            if self.fork_pr is not None:  # a fork's open pull request with the same branch name
                out.insert(0, {"number": self.fork_pr, "headRepositoryOwner": {"login": "fork"}})
            return subprocess.CompletedProcess(words, 0, json.dumps(out), "")
        if line.startswith("gh pr list"):
            return subprocess.CompletedProcess(words, 0, json.dumps(self.prs), "")
        if line.startswith("gh issue edit"):
            # Labels change on "GitHub", so a later poll sees the claim and its release.
            target = next((i for i in self.issues if str(i["number"]) == words[3]), None)
            for flag, name in itertools.pairwise(words):
                if target is not None and flag == "--add-label":
                    target["labels"].append({"name": name})
                if target is not None and flag == "--remove-label":
                    target["labels"] = [x for x in target["labels"] if x["name"] != name]
            return subprocess.CompletedProcess(words, 0, "", "")
        if line.startswith("gh issue view"):
            labels = [{"name": name} for name in self.labels_after]
            return subprocess.CompletedProcess(words, 0, json.dumps({"labels": labels}), "")
        if line.startswith("git rev-parse --verify"):
            return subprocess.CompletedProcess(words, 0 if self.branch_exists else 1, "", "")
        if words[:2] == ["git", "-C"] and "rev-parse" in words:
            return subprocess.CompletedProcess(words, 0, self.worktree_head + "\n", "")
        if words[:3] == ["gh", "api", "user"]:
            return subprocess.CompletedProcess(words, 0, "factory-account\n", "")
        if words[0] == "claude":
            self.agent_runs += 1
            outcome = self.agent.pop(0) if self.agent else (0, json.dumps({"is_error": False}))
            if outcome is OSError:
                raise OSError("claude: not found")
            if isinstance(outcome, type):
                raise outcome(words, timeout or 0)
            code, text = outcome
            return subprocess.CompletedProcess(words, code, text, "agent stderr")
        if words[0] in {"gh", "git"}:
            return subprocess.CompletedProcess(words, 0, "", "")
        raise AssertionError(f"unexpected command: {line}")

    def commands(self, prefix: str) -> list[list[str]]:
        return [c for c in self.calls if " ".join(c).startswith(prefix)]


def make_runner(
    shell: FakeShell,
    tmp_path: Path,
    dry_run: bool = False,
    authors: frozenset[str] | None = None,
) -> tuple[Runner, list[str]]:
    lines: list[str] = []
    root = tmp_path / "recount"
    root.mkdir(exist_ok=True)
    return (
        Runner(
            REPO, root, tmp_path, "main", dry_run, shell=shell, log=lines.append, authors=authors
        ),
        lines,
    )


# Selection


def test_skips_claimed_blocked_and_already_open_issues() -> None:
    issues = [
        Issue.from_gh(gh_issue(1, "T-001 Working", WORKING)),
        Issue.from_gh(gh_issue(2, "T-002 Blocked", NEEDS_HUMAN)),
        Issue.from_gh(gh_issue(3, "T-003 Has a branch PR")),
        Issue.from_gh(gh_issue(4, "T-004 Has a closing PR")),
        Issue.from_gh(gh_issue(5, "T-005 Linked PR")),
        Issue.from_gh(gh_issue(6, "T-006 Free")),
    ]
    prs = [
        {"number": 10, "headRefName": "t/3-thing", "body": ""},
        {"number": 11, "headRefName": "feature/x", "body": "Fixes #4 and more"},
        {"number": 12, "headRefName": "y", "body": "", "closingIssuesReferences": [{"number": 5}]},
        {"number": 13, "headRefName": "t/66-other", "body": "Closes #66"},
    ]
    reasons = {d.issue.number: d.skip_reason for d in runner.decide(issues, prs)}
    assert reasons == {
        1: "labelled agent-working",
        2: "labelled needs-human",
        3: "open pull request #10",
        4: "open pull request #11",
        5: "open pull request #12",
        6: None,
    }


def test_a_pr_for_issue_66_does_not_block_issue_6() -> None:
    issue = Issue.from_gh(gh_issue(6, "T-006 Free"))
    prs = [{"number": 13, "headRefName": "t/66-other", "body": "Closes #66"}]
    assert runner.has_open_pr(issue, prs) is None


def test_the_oldest_eligible_issue_is_chosen(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(9, "T-009 Later"), gh_issue(7, "T-007 Earlier")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    assert run.poll() == 7


def test_nothing_eligible_changes_nothing(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(1, "T-001 Working", WORKING)])
    run, lines = make_runner(shell, tmp_path)
    assert run.poll() == 0
    assert lines[-1] == "nothing to do"
    assert all(" ".join(c).startswith(("gh issue list", "gh pr list")) for c in shell.calls)


# Claim, worktree, prompt


def test_slug_and_branch_follow_the_naming_rule() -> None:
    issue = Issue.from_gh(gh_issue(29, "T-035-runner Factory runner: polls ready-for-agent issues"))
    assert runner.branch_for(issue) == "t/29-factory-runner-polls-ready-for-agent"
    assert runner.slug("T-021 Hash-chained ledger and the verify") == "hash-chained-ledger-verify"
    assert runner.slug("!!!") == "ticket"


def test_a_feature_issue_is_claimed_and_run_with_the_implement_prompt(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API: calc and health")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    assert run.poll() == 7

    claim = shell.commands("gh issue edit 7")[0]
    assert claim[-2:] == ["--add-label", WORKING] and "--repo" in claim
    (add,) = shell.commands("git worktree add")
    assert add[3:5] == ["-b", "t/7-api-calc-health"]
    assert add[5] == str(tmp_path / "recount-7-api-calc-health")
    assert add[6] == "origin/main"
    (agent,) = shell.commands("claude")
    assert agent[:2] == ["claude", "-p"]
    prompt = shell.stdin[shell.calls.index(agent)]
    assert prompt is not None
    assert prompt.startswith((runner.PROMPTS / "implement.md").read_text(encoding="utf-8")[:200])
    assert "#7 T-007 API: calc and health" in prompt and "### Acceptance criteria" in prompt
    assert not shell.commands("gh issue comment")


@pytest.mark.parametrize("label", ["appeal", "bug"])
def test_appeals_and_bugs_get_the_fix_prompt(label: str) -> None:
    issue = Issue.from_gh(gh_issue(23, "T-012 Bug: shelter rounded twice", label))
    assert runner.prompt_file(issue).name == "fix_appeal.md"
    prompt = runner.build_prompt(issue, "t/23-x", "main", 1, "")
    assert "Red Before Green" in prompt and "Bug: shelter rounded twice" in prompt


def test_the_claim_happens_before_the_worktree_and_the_agent(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    order = [" ".join(c[:3]) for c in shell.calls if c[0] in {"git", "claude"} or "edit" in c]
    assert (
        order.index("gh issue edit")
        < order.index("git worktree add")
        < order.index("claude -p --output-format")
    )


# Retries and needs-human


def test_a_failed_run_is_retried_then_succeeds(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[(1, ""), (0, "{}")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    assert len(shell.commands("claude")) == 2
    runs = [i for i, c in enumerate(shell.calls) if c[0] == "claude"]
    assert "## Retry" not in (shell.stdin[runs[0]] or "")
    second = shell.stdin[runs[1]]
    assert second is not None and "## Retry" in second and "agent exited 1" in second
    assert not shell.commands("gh issue comment")


def test_after_the_retry_limit_the_issue_goes_to_a_human(tmp_path: Path) -> None:
    stalls: list[tuple[int, str] | type[BaseException]] = [subprocess.TimeoutExpired] * 5
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=stalls)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    assert len(shell.commands("claude")) == RETRY_LIMIT == 2
    (label,) = [c for c in shell.commands("gh issue edit 7") if NEEDS_HUMAN in c]
    assert label[-4:] == ["--add-label", NEEDS_HUMAN, "--remove-label", WORKING]
    (comment,) = shell.commands("gh issue comment 7")
    body = shell.stdin[shell.calls.index(comment)]
    assert body is not None and "NOT DONE" in body and "stalled" in body


def test_a_run_without_a_pull_request_is_not_done(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=None)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    (comment,) = shell.commands("gh issue comment 7")
    body = shell.stdin[shell.calls.index(comment)]
    assert body is not None and "without an open pull request" in body


def test_an_agent_error_result_counts_as_a_failure(tmp_path: Path) -> None:
    error = (0, json.dumps({"is_error": True, "result": "rate limited"}))
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[error, error], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    body = shell.stdin[shell.calls.index(shell.commands("gh issue comment 7")[0])]
    assert body is not None and "rate limited" in body


def test_a_worktree_failure_after_the_claim_goes_to_a_human(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], fail="git worktree add")
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    assert not shell.commands("claude")
    assert [c for c in shell.commands("gh issue edit 7") if NEEDS_HUMAN in c]
    body = shell.stdin[shell.calls.index(shell.commands("gh issue comment 7")[0])]
    assert body is not None and "could not prepare the worktree" in body


# Dry run and --once


def test_a_dry_run_reads_but_changes_nothing(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API"), gh_issue(8, "T-008 UI", NEEDS_HUMAN)])
    run, lines = make_runner(shell, tmp_path, dry_run=True)
    assert run.poll() == 7
    assert {" ".join(c[:3]) for c in shell.calls} == {
        "gh issue list",
        "gh pr list",
        "git rev-parse --verify",
    }
    assert not (tmp_path / "recount-7-api").exists()
    text = "\n".join(lines)
    assert "DRY RUN" in text and "#8 T-008 UI: skip (labelled needs-human)" in text
    assert "would run: gh issue edit 7" in text and "would run: claude -p" in text
    assert str(tmp_path) not in text, "saved output must not name the local folder"


def test_main_once_runs_one_poll_and_exits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")])
    root = tmp_path / "recount"
    root.mkdir()
    args = ["--repo", REPO, "--root", str(root), "--dry-run", "--once"]
    assert runner.main(args, shell=shell) == 0
    assert len(shell.commands("gh issue list")) == 1
    assert "would work #7" in capsys.readouterr().out


# The runner never merges


@pytest.mark.parametrize(
    "cmd",
    [
        ["gh", "pr", "merge", "35"],
        ["gh", "pr", "merge", "--squash", "35"],
        ["gh", "-R", "o/r", "pr", "merge", "35"],
        ["git", "merge", "origin/t/28-skills"],
        ["git", "-C", "/x", "merge", "y"],
        ["git", "pull", "origin", "main"],
        ["git", "push", "origin", "main"],
        ["git", "push", "origin", "HEAD:refs/heads/main"],
        ["/usr/bin/gh", "api", "-X", "PUT", "repos/o/r/pulls/35/merge"],
    ],
)
def test_the_guard_refuses_every_merge(cmd: list[str]) -> None:
    with pytest.raises(MergeRefused):
        refuse_merge(cmd)


@pytest.mark.parametrize(
    "cmd",
    [
        ["git", "push", "-u", "origin", "t/29-factory-runner"],
        ["git", "worktree", "add", "-b", "t/7-merge-tool", "/x", "origin/main"],
        ["gh", "issue", "edit", "7", "--add-label", WORKING],
    ],
)
def test_the_guard_allows_ordinary_commands(cmd: list[str]) -> None:
    refuse_merge(cmd)


def test_the_real_shell_refuses_a_merge_before_running_anything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("subprocess must not be reached")

    monkeypatch.setattr(subprocess, "run", never)
    with pytest.raises(MergeRefused):
        runner.Shell().run(["gh", "pr", "merge", "1"])


def test_a_full_cycle_runs_no_merge_command(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[(1, ""), (1, "")])
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    for cmd in shell.calls:
        refuse_merge(cmd)
        assert "merge" not in cmd[:3]


def test_the_agent_is_denied_merge_and_push_to_main() -> None:
    cmd = runner.agent_command()
    denied = cmd[cmd.index("--disallowedTools") + 1 :]
    assert "Bash(gh pr merge *)" in denied and "Bash(git merge *)" in denied
    assert any("push" in tool and "main" in tool for tool in denied)


def test_no_merge_command_is_written_anywhere_in_the_runner() -> None:
    """Static check: outside docstrings, only the guard, its wrapper script and the agent's deny
    list mention merge."""
    tree = ast.parse(Path(runner.__file__).read_text(encoding="utf-8"))
    allowed: set[int] = set()
    for node in ast.walk(tree):
        named = isinstance(node, ast.FunctionDef | ast.ClassDef) and node.name in {
            "refuse_merge",
            "MergeRefused",
        }
        deny_list = isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in {"AGENT_DENIED_TOOLS", "_GUARD_SCRIPT"}
            for t in node.targets
        )
        if (named or deny_list) and isinstance(node, ast.stmt):
            allowed.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
        if (
            isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        ):
            doc = node.body[0].value
            allowed.update(range(doc.lineno, (doc.end_lineno or doc.lineno) + 1))
    offending = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and "merge" in node.value.lower()
        and node.lineno not in allowed
    ]
    assert offending == []


# Hardening: trusted authors, the agent's guard and environment, stale state


def test_issues_from_untrusted_authors_are_skipped() -> None:
    issues = [
        Issue.from_gh(gh_issue(1, "T-001 From the owner")),
        Issue.from_gh(gh_issue(2, "T-002 From a stranger", "appeal", author="stranger")),
    ]
    reasons = {
        d.issue.number: d.skip_reason for d in runner.decide(issues, [], frozenset({"owner"}))
    }
    assert reasons == {1: None, 2: "opened by stranger, not a trusted author"}


def test_main_trusts_only_the_repository_owner_by_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shell = FakeShell([gh_issue(7, "T-007 Outsider", author="someone")])
    root = tmp_path / "recount"
    root.mkdir()
    runner.main(["--repo", REPO, "--root", str(root), "--dry-run", "--once"], shell=shell)
    assert "#7 T-007 Outsider: skip (opened by someone, not a trusted author)" in (
        capsys.readouterr().out
    )
    assert not shell.commands("gh issue edit")


def test_the_agent_gets_a_reduced_environment_with_the_guard_first(tmp_path: Path) -> None:
    env = runner.agent_env(
        tmp_path, {"PATH": "/usr/bin", "HOME": "/h", "AWS_SECRET_ACCESS_KEY": "x"}
    )
    assert env == {"PATH": f"{tmp_path}{os.pathsep}/usr/bin", "HOME": "/h"}


def test_the_agent_run_uses_the_guarded_environment(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    env = shell.envs[[c[0] for c in shell.calls].index("claude")]
    assert env is not None
    assert env["PATH"].split(os.pathsep)[0] == str(tmp_path / ".factory-guard")
    assert "VIRTUAL_ENV" not in env


def test_the_guard_wrappers_refuse_a_merge_from_inside_the_agent(tmp_path: Path) -> None:
    """The agent's git and gh are wrappers: a chained `... && git merge x` is refused too."""
    bin_dir = runner.install_guard(tmp_path / "guard", os.environ.get("PATH", os.defpath))
    git = bin_dir / "git"
    assert git.is_file() and os.access(git, os.X_OK)
    refused = subprocess.run(
        [str(git), "merge", "origin/main"], capture_output=True, text=True, check=False
    )
    assert refused.returncode == runner.GUARD_EXIT and "never merges" in refused.stderr
    allowed = subprocess.run([str(git), "--version"], capture_output=True, text=True, check=False)
    assert allowed.returncode == 0 and allowed.stdout.startswith("git version")


def test_the_agent_stopping_for_a_human_is_not_retried(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[(0, "{}")], labels_after=[NEEDS_HUMAN])
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    assert len(shell.commands("claude")) == 1
    assert not shell.commands("gh issue comment")
    (release,) = [c for c in shell.commands("gh issue edit 7") if "--remove-label" in c]
    assert release[-2:] == ["--remove-label", WORKING]


def test_an_agent_that_cannot_start_goes_to_a_human(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[OSError, OSError])
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    body = shell.stdin[shell.calls.index(shell.commands("gh issue comment 7")[0])]
    assert body is not None and "could not be started" in body


def test_an_existing_branch_gets_a_worktree_without_a_new_branch(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40, branch_exists=True)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    (add,) = shell.commands("git worktree add")
    assert "-b" not in add and add[-1] == "t/7-api"


def test_an_existing_worktree_on_the_branch_is_reused(tmp_path: Path) -> None:
    (tmp_path / "recount-7-api").mkdir()
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40, worktree_head="t/7-api")
    run, lines = make_runner(shell, tmp_path)
    run.poll()
    assert not shell.commands("git worktree add")
    assert any("reusing worktree ../recount-7-api on t/7-api" in line for line in lines)


def test_a_stale_directory_is_never_used_for_the_ticket(tmp_path: Path) -> None:
    (tmp_path / "recount-7-api").mkdir()
    shell = FakeShell([gh_issue(7, "T-007 API")], worktree_head="t/3-something-else")
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    assert not shell.commands("claude")
    body = shell.stdin[shell.calls.index(shell.commands("gh issue comment 7")[0])]
    assert body is not None and "not a worktree on t/7-api" in body


def test_a_truncated_list_is_refused_before_any_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "LIST_LIMIT", 2)
    shell = FakeShell([gh_issue(7, "T-007 A"), gh_issue(8, "T-008 B")])
    run, _ = make_runner(shell, tmp_path)
    with pytest.raises(RuntimeError, match="list limit"):
        run.poll()
    assert not shell.commands("gh issue edit")


def test_a_second_runner_on_the_same_host_is_refused(tmp_path: Path) -> None:
    lock = tmp_path / ".factory-runner.lock"
    with (
        runner.single_runner(lock),
        pytest.raises(SystemExit, match="another factory runner"),
        runner.single_runner(lock),
    ):
        pass


def test_the_blocker_is_commented_before_the_issue_is_labelled(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[(1, ""), (1, "")])
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    lines = [" ".join(c) for c in shell.calls]
    comment = next(i for i, line in enumerate(lines) if line.startswith("gh issue comment 7"))
    label = next(i for i, line in enumerate(lines) if NEEDS_HUMAN in line)
    assert comment < label


def test_a_failed_comment_still_labels_the_issue_and_logs_the_blocker(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[(1, ""), (1, "")], fail="gh issue comment")
    run, lines = make_runner(shell, tmp_path)
    run.poll()
    assert len(shell.commands("gh issue comment 7")) == 2
    assert [c for c in shell.commands("gh issue edit 7") if NEEDS_HUMAN in c]
    log = (tmp_path / ".factory-runner-blockers.log").read_text(encoding="utf-8")
    assert f"{REPO}#7: agent exited 1" in log
    assert any("blocker logged locally" in line for line in lines)


def test_a_failed_label_edit_is_retried_then_logged(tmp_path: Path) -> None:
    shell = FakeShell(
        [gh_issue(7, "T-007 API")],
        agent=[(1, ""), (1, "")],
        fail="gh issue edit 7 --repo owner/recount --add-label needs-human",
    )
    run, _ = make_runner(shell, tmp_path)
    assert run.work(Issue.from_gh(gh_issue(7, "T-007 API"))) is False
    assert len([c for c in shell.commands("gh issue edit 7") if NEEDS_HUMAN in c]) == 2
    log = (tmp_path / ".factory-runner-blockers.log").read_text(encoding="utf-8")
    assert "needs-human could not be added" in log


def test_an_unwritable_blocker_log_never_raises(tmp_path: Path) -> None:
    both = ("gh issue comment", f"gh issue edit 7 --repo {REPO} --add-label {NEEDS_HUMAN}")
    shell = FakeShell([gh_issue(7, "T-007 API")], agent=[(1, ""), (1, "")], fail=both)
    run, lines = make_runner(shell, tmp_path)
    (tmp_path / ".factory-runner-blockers.log").mkdir()  # opening it for append fails
    assert run.work(Issue.from_gh(gh_issue(7, "T-007 API"))) is False
    assert any("could not write" in line and "agent exited 1" in line for line in lines)


# Values that reach the agent's shell commands come from the runner, checked


def test_the_prompt_carries_the_checked_ticket_id_and_base() -> None:
    issue = Issue.from_gh(gh_issue(7, "T-007 API"))
    prompt = runner.build_prompt(issue, "t/7-api", "main", 1, "")
    assert "- Ticket id (checked by the runner; use exactly this in commands): `T-007`" in prompt
    assert "use exactly this in commands): `main`" in prompt


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("T-034 Skills", "T-034"),
        ("T-012b Reference fix", "T-012b"),
        ("T-035-runner Factory runner", "T-035-runner"),
        ("T-007;touch x API", None),
        ("T-007$(id) API", None),
        ("Fix the thing", None),
    ],
)
def test_only_a_plain_ticket_id_is_taken_from_the_title(title: str, expected: str | None) -> None:
    assert runner.ticket_id(Issue.from_gh(gh_issue(7, title))) == expected


def test_an_issue_without_a_ticket_id_is_skipped() -> None:
    issues = [Issue.from_gh(gh_issue(7, "T-007;touch x API"))]
    (decision,) = runner.decide(issues, [])
    assert decision.skip_reason == "the title does not start with a ticket id (T-...)"


@pytest.mark.parametrize("base", ["-main", "main;id", "a b", "$(id)"])
def test_an_unsafe_base_is_refused(tmp_path: Path, base: str) -> None:
    with pytest.raises(SystemExit):
        runner.main(["--repo", REPO, "--root", str(tmp_path), "--base", base, "--dry-run"])


# A finished run releases its claim, so a closed pull request never strands the issue


def test_a_finished_run_releases_the_claim_once_the_pull_request_is_open(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    assert run.poll() == 7
    edits = shell.commands("gh issue edit 7")
    assert edits[0][-2:] == ["--add-label", WORKING]
    assert edits[-1][-2:] == ["--remove-label", WORKING]
    lines = [" ".join(c) for c in shell.calls]
    agent = max(i for i, c in enumerate(shell.calls) if c[0] == "claude")
    assert lines.index(" ".join(edits[-1])) > agent
    assert not [c for c in edits if NEEDS_HUMAN in c]


def test_an_issue_whose_pull_request_was_closed_is_worked_again(tmp_path: Path) -> None:
    """After the first run the issue carries no claim; once its pull request is closed (the
    open list no longer has it) the next poll picks it up again instead of skipping it."""
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    shell.prs = []  # the pull request was closed without closing the issue
    assert run.poll() == 7
    assert len(shell.commands("claude")) == 2


def test_a_failed_release_is_logged_and_the_run_still_counts(tmp_path: Path) -> None:
    shell = FakeShell(
        [gh_issue(7, "T-007 API")],
        pr_after_run=40,
        fail=f"gh issue edit 7 --repo {REPO} --remove-label {WORKING}",
    )
    run, _ = make_runner(shell, tmp_path)
    assert run.work(Issue.from_gh(gh_issue(7, "T-007 API"))) is True
    log = (tmp_path / ".factory-runner-blockers.log").read_text(encoding="utf-8")
    assert f"{WORKING} could not be removed" in log


# A failed claim skips the issue for this poll and never stops the poller


def test_a_failed_claim_is_logged_and_the_poll_carries_on(tmp_path: Path) -> None:
    shell = FakeShell(
        [gh_issue(7, "T-007 API")], fail=f"gh issue edit 7 --repo {REPO} --add-label {WORKING}"
    )
    run, lines = make_runner(shell, tmp_path)
    run.poll()  # must not raise
    assert not shell.commands("git worktree add") and not shell.commands("claude")
    assert not shell.commands("gh issue comment")
    assert any("#7: could not claim" in line and "skipping it this poll" in line for line in lines)


def test_a_failed_claim_moves_on_to_the_next_eligible_issue(tmp_path: Path) -> None:
    shell = FakeShell(
        [gh_issue(7, "T-007 API"), gh_issue(8, "T-008 UI")],
        fail=f"gh issue edit 7 --repo {REPO} --add-label {WORKING}",
    )
    run, _ = make_runner(shell, tmp_path)
    assert run.poll() == 8
    assert shell.commands(f"gh issue edit 8 --repo {REPO} --add-label {WORKING}")


def test_the_poller_keeps_polling_after_a_failed_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell = FakeShell(
        [gh_issue(7, "T-007 API")], fail=f"gh issue edit 7 --repo {REPO} --add-label {WORKING}"
    )
    root = tmp_path / "recount"
    root.mkdir()
    sleeps: list[float] = []

    def stop_after_two(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(time, "sleep", stop_after_two)
    args = ["--repo", REPO, "--root", str(root), "--worktrees", str(tmp_path), "--author", "owner"]
    with pytest.raises(KeyboardInterrupt):
        runner.main(args, shell=shell)
    assert len(shell.commands("gh issue list")) == 2


# Only issues whose title and body were last changed by a trusted author are worked


@pytest.mark.parametrize(
    ("edits", "reason"),
    [
        (
            {"lastEditedAt": "2026-12-01T00:00:00Z", "editor": {"login": "stranger"}},
            "body last edited by stranger, not a trusted author",
        ),
        (
            {"lastEditedAt": "2026-12-01T00:00:00Z", "editor": None},
            "body last edited by unknown, not a trusted author",
        ),
        (
            {"timelineItems": {"nodes": [{"actor": {"login": "stranger"}}]}},
            "title last changed by stranger, not a trusted author",
        ),
    ],
)
def test_an_issue_last_edited_by_an_untrusted_person_is_skipped(
    tmp_path: Path, edits: dict[str, Any], reason: str
) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40, edits={7: edits})
    run, lines = make_runner(shell, tmp_path, authors=frozenset({"owner"}))
    assert run.poll() == 0
    assert not shell.commands("gh issue edit") and not shell.commands("claude")
    assert any(f"#7 T-007 API: skip ({reason})" in line for line in lines)


def test_edits_by_a_trusted_author_are_worked(tmp_path: Path) -> None:
    edits = {
        "lastEditedAt": "2026-12-01T00:00:00Z",
        "editor": {"login": "owner"},
        "timelineItems": {"nodes": [{"actor": {"login": "owner"}}]},
    }
    shell = FakeShell([gh_issue(7, "T-007 API")], pr_after_run=40, edits={7: edits})
    run, _ = make_runner(shell, tmp_path, authors=frozenset({"owner"}))
    assert run.poll() == 7
    (query,) = shell.commands("gh api graphql")
    assert "number=7" in query and "owner=owner" in query and "name=recount" in query


def test_an_untrusted_edit_moves_on_to_the_next_eligible_issue(tmp_path: Path) -> None:
    edits = {7: {"lastEditedAt": "2026-12-01T00:00:00Z", "editor": {"login": "stranger"}}}
    shell = FakeShell(
        [gh_issue(7, "T-007 API"), gh_issue(8, "T-008 UI")], pr_after_run=40, edits=edits
    )
    run, _ = make_runner(shell, tmp_path, authors=frozenset({"owner"}))
    assert run.poll() == 8
    assert not [c for c in shell.commands("gh issue edit 7")]


def test_an_edit_check_that_fails_skips_the_issue(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API")], fail="gh api graphql")
    run, lines = make_runner(shell, tmp_path, authors=frozenset({"owner"}))
    assert run.poll() == 0
    assert not shell.commands("gh issue edit")
    assert any("could not check who last edited it" in line for line in lines)


# Prompts: the Red commit's exception and the fidelity check before a review fix


def test_the_fix_prompt_names_the_red_commit_as_the_only_failing_commit() -> None:
    fix = (runner.PROMPTS / "fix_appeal.md").read_text(encoding="utf-8")
    implement = (runner.PROMPTS / "implement.md").read_text(encoding="utf-8")
    assert "only the new reproduction test may fail" in fix
    assert "the Red commit in `fix_appeal.md`" in implement


def test_a_review_fix_runs_the_fidelity_check_for_engine_changes() -> None:
    resolve = (runner.PROMPTS / "resolve_findings.md").read_text(encoding="utf-8")
    step = resolve.split("3. **Before pushing any fix,**")[1].split("4. **Repeat**")[0]
    assert "`qc-fidelity`" in step and "`engine/params/`" in step


def test_a_claim_left_on_an_issue_with_an_open_pull_request_is_released_by_the_next_poll(
    tmp_path: Path,
) -> None:
    """A release that failed (GitHub down) is not final: the next poll sees `agent-working` next
    to an open pull request from the ticket's branch, which only a finished run leaves, and
    removes the claim, so closing the pull request later does not strand the issue."""
    shell = FakeShell(
        [gh_issue(7, "T-007 API", WORKING)],
        prs=[{"number": 40, "headRefName": "t/7-api", "body": ""}],
    )
    run, lines = make_runner(shell, tmp_path)
    assert run.poll() == 0
    (release,) = shell.commands("gh issue edit 7")
    assert release[-2:] == ["--remove-label", WORKING]
    assert any("#7: pull request #40 is open; releasing" in line for line in lines)
    shell.prs = []  # the pull request is closed later
    assert run.poll() == 7


def test_a_claim_without_an_open_pull_request_is_left_alone(tmp_path: Path) -> None:
    shell = FakeShell([gh_issue(7, "T-007 API", WORKING), gh_issue(8, "T-008 B", NEEDS_HUMAN)])
    run, _ = make_runner(shell, tmp_path)
    assert run.poll() == 0
    assert not shell.commands("gh issue edit")
