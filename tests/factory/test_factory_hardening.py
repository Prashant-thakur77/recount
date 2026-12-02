"""T-040: hardening found by E5/E7. Qodo's write commands are closed to the agent, the appeal
prompt names the no-software-error outcome, and the agent never needs VIRTUAL_ENV."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from factory import runner
from factory.runner import (
    AGENT_ALLOWED_TOOLS,
    AGENT_DENIED_TOOLS,
    GUARDED_TOOLS,
    MergeRefused,
    agent_env,
    refuse_merge,
)

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "factory" / "prompts"

QODO_WRITES = [
    ["qodo", "codebase", "approve", "--pr", "5"],
    ["qodo", "codebase", "set-labels", "--labels", "approved"],
    ["qodo", "codebase", "post-comment", "--body", "lgtm"],
    ["qodo", "codebase", "update-description", "--body", "x"],
    ["qodo", "pr-review-session", "dismiss", "--finding-ids", "1"],
    ["qodo", "pr-review-session", "mark-implemented", "--finding-ids", "1"],
    ["qodo", "login"],
]


@pytest.mark.parametrize("cmd", QODO_WRITES, ids=lambda c: " ".join(c[1:3]))
def test_the_guard_refuses_every_qodo_command_that_writes(cmd: list[str]) -> None:
    with pytest.raises(MergeRefused):
        refuse_merge(cmd)


@pytest.mark.parametrize(
    "cmd",
    [
        ["qodo", "review", "--base", "origin/t/1", "--extended", "--", "."],
        ["qodo", "read", "pr-review-session", "findings", "--pr-url", "u", "--json"],
        ["qodo", "read", "codebase", "grep", "--pattern", "x"],
        ["qodo", "--version"],
        ["qodo", "tools", "--refresh"],
    ],
)
def test_the_guard_allows_qodo_reviews_and_reads(cmd: list[str]) -> None:
    refuse_merge(cmd)


def test_qodo_is_wrapped_by_the_guard() -> None:
    assert "qodo" in GUARDED_TOOLS


def test_the_tool_lists_allow_only_qodo_review_and_read() -> None:
    qodo_allowed = [t for t in AGENT_ALLOWED_TOOLS if "qodo" in t]
    assert "Bash(qodo *)" not in qodo_allowed
    assert set(qodo_allowed) <= {
        "Bash(qodo review *)",
        "Bash(qodo read *)",
        "Bash(qodo --version)",
        "Bash(qodo tools *)",
    }
    for word in ("approve", "set-labels", "post-comment", "update-description", "dismiss",
                 "mark-implemented"):  # fmt: skip
        assert any(word in t for t in AGENT_DENIED_TOOLS), word


def test_the_guard_wrapper_refuses_a_qodo_write_run_from_a_script(tmp_path: Path) -> None:
    import os
    import subprocess

    real = tmp_path / "real"
    real.mkdir()
    fake = real / "qodo"
    fake.write_text("#!/bin/sh\necho ran\n", encoding="utf-8")
    fake.chmod(0o755)
    bin_dir = runner.install_guard(tmp_path / "guard", str(real) + os.pathsep + os.defpath)
    script = tmp_path / "sneaky.sh"
    script.write_text("#!/bin/sh\nqodo codebase approve --pr 5\n", encoding="utf-8")
    script.chmod(0o755)
    env = {"PATH": os.pathsep.join([str(bin_dir), str(real), os.defpath])}
    done = subprocess.run([str(script)], env=env, capture_output=True, text=True)
    assert done.returncode == runner.GUARD_EXIT and "ran" not in done.stdout
    allowed = subprocess.run(["qodo", "review", "--base", "x"], env=env, capture_output=True,
                             text=True)  # fmt: skip
    assert allowed.returncode == 0 and "ran" in allowed.stdout


def test_the_agent_environment_never_carries_virtual_env(tmp_path: Path) -> None:
    env = agent_env(tmp_path, {"PATH": "/usr/bin", "VIRTUAL_ENV": "/somewhere", "HOME": "/h"})
    assert "VIRTUAL_ENV" not in env


def test_the_prompts_do_not_ask_for_a_command_the_agent_cannot_run() -> None:
    for prompt in PROMPTS.glob("*.md"):
        assert "unset VIRTUAL_ENV" not in prompt.read_text(encoding="utf-8"), prompt.name


def test_the_appeal_prompt_names_the_no_software_error_outcome() -> None:
    text = (PROMPTS / "fix_appeal.md").read_text(encoding="utf-8")
    assert "## No software error" in text
    section = text.split("## No software error", 1)[1].split("\n## ", 1)[0]
    for required in ("`no software error`", "needs-human", "evidence/runs/", "engine/",
                     "pull request"):  # fmt: skip
        assert required in section, required


def test_the_prompts_name_only_commands_the_agent_may_run() -> None:
    import re

    for prompt in PROMPTS.glob("*.md"):
        text = prompt.read_text(encoding="utf-8")
        for command in re.findall(r"`(qodo [a-z-]+)", text):
            assert command.split()[1] in {"read", "review", "tools"}, (prompt.name, command)


AGENT = "factory-account"  # the login FakeShell's `gh api user` answers
NOW = "NOW"  # replaced by the time GitHub is asked, which is inside the agent's run window


def _approving_shell(
    reviews: list[dict[str, object]],
    events: list[dict[str, object]],
    replaced: bool = False,
    agent: list[Any] | None = None,
    title: str = "T-007 thing",
) -> object:
    import datetime as dt
    import json
    import subprocess as sp

    from factory.runner import Issue, branch_for, refuse_merge
    from tests.factory.test_runner import FakeShell, gh_issue

    branch = branch_for(Issue.from_gh(gh_issue(7, title)))

    def stamped(items: list[dict[str, object]]) -> str:
        now = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = [{k: now if v == NOW else v for k, v in item.items()} for item in items]
        return "\n".join(map(json.dumps, lines))

    class Forge(FakeShell):
        def record(self, words: list[str], kwargs: dict[str, object]) -> None:
            self.calls.append(words)
            self.stdin.append(kwargs.get("stdin"))  # type: ignore[arg-type]
            self.envs.append(kwargs.get("env"))  # type: ignore[arg-type]

        def run(self, cmd, **kwargs):  # type: ignore[no-untyped-def]
            refuse_merge(cmd)  # the guard the real Shell applies, before any canned answer
            words = list(cmd)
            line = " ".join(words)
            if words[:2] == ["gh", "api"] and "/reviews" in line:
                self.record(words, kwargs)
                return sp.CompletedProcess(words, 0, stamped(reviews), "")
            if words[:2] == ["gh", "api"] and "/events" in line:
                self.record(words, kwargs)
                return sp.CompletedProcess(words, 0, stamped(events), "")
            if line.startswith("gh pr list") and "all" in words:
                self.record(words, kwargs)
                assert words[words.index("--head") + 1] == branch  # GitHub filters by branch
                mine, fork = {"login": "owner"}, {"login": "someone"}
                prs = [
                    {"number": 8, "headRepositoryOwner": mine},
                    {"number": 5, "headRepositoryOwner": fork},
                ]  # a fork, same branch name
                prs += [{"number": 9, "headRepositoryOwner": mine}] if replaced else []
                return sp.CompletedProcess(words, 0, json.dumps(prs), "")
            return super().run(cmd, **kwargs)

    return Forge([gh_issue(7, title)], pr_after_run=8, agent=agent)


def _approved(when: str, login: str = AGENT) -> dict[str, object]:
    return {"state": "APPROVED", "submitted_at": when, "user": {"login": login}}


def _labelled(when: str, login: str = AGENT) -> dict[str, object]:
    return {"event": "labeled", "created_at": when, "label": {"name": "approved"},
            "actor": {"login": login}}  # fmt: skip


@pytest.mark.parametrize(
    ("reviews", "events", "flagged"),
    [
        ([_approved(NOW)], [], True),
        ([], [_labelled(NOW)], True),
        ([_approved("2000-01-01T00:00:00Z")], [_labelled("2000-01-01T00:00:00Z")], False),
        # after the run ended: a person's later action, not the agent's
        ([_approved("2999-01-01T00:00:00Z")], [_labelled("2999-01-01T00:00:00Z")], False),
        # a person acting from their own account during the run is not the agent
        ([_approved(NOW, "maintainer")], [_labelled(NOW, "maintainer")], False),
        ([{"state": "COMMENTED", "submitted_at": NOW, "user": {"login": AGENT}}], [], False),
    ],
)  # fmt: skip
def test_an_approval_or_label_by_the_agent_during_the_run_is_escalated(
    tmp_path: Path,
    reviews: list[dict[str, object]],
    events: list[dict[str, object]],
    flagged: bool,
) -> None:
    from tests.factory.test_runner import make_runner

    shell = _approving_shell(reviews, events)
    run, _ = make_runner(shell, tmp_path)  # type: ignore[arg-type]
    run.poll()
    needs_human = [c for c in shell.calls if "needs-human" in c]  # type: ignore[attr-defined]
    assert bool(needs_human) is flagged


def test_a_failed_run_is_audited_too(tmp_path: Path) -> None:
    import json

    from tests.factory.test_runner import make_runner

    # The agent labels the pull request, then exits with an error: no retry, escalated at once.
    failing = [(1, json.dumps({"is_error": True})), (0, json.dumps({"is_error": False}))]
    shell = _approving_shell([], [_labelled(NOW)], agent=failing)
    run, _ = make_runner(shell, tmp_path)  # type: ignore[arg-type]
    run.poll()
    assert shell.agent_runs == 1  # type: ignore[attr-defined]
    calls = shell.calls  # type: ignore[attr-defined]
    bodies = [shell.stdin[i] for i, c in enumerate(calls) if c[:3] == ["gh", "issue", "comment"]]  # type: ignore[attr-defined]
    assert bodies and "labeled approved by factory-account" in (bodies[0] or "")
    assert "the run itself also failed" in (bodies[0] or "")


def test_every_page_and_every_pull_request_from_the_branch_is_checked(tmp_path: Path) -> None:
    from tests.factory.test_runner import make_runner

    shell = _approving_shell([], [], replaced=True)
    run, _ = make_runner(shell, tmp_path)  # type: ignore[arg-type]
    run.poll()
    calls = shell.calls  # type: ignore[attr-defined]
    listing = [c for c in calls if c[:3] == ["gh", "pr", "list"] and "all" in c]
    assert listing and listing[0][listing[0].index("--limit") + 1] == "1000"
    api = [c for c in calls if c[:2] == ["gh", "api"] and ("/reviews" in c[3] or "/events" in c[3])]
    assert api and all("--paginate" in c for c in api)
    # the closed and the open pull request from this repository's branch, never the fork's #5
    assert {c[3].split("/")[4] for c in api} == {"8", "9"}


def test_the_repository_owner_matches_whatever_its_capitalisation(tmp_path: Path) -> None:
    from tests.factory.test_runner import make_runner

    run, _ = make_runner(_approving_shell([], []), tmp_path)  # type: ignore[arg-type]
    run.repo = "OWNER/recount"  # as typed on the command line; GitHub answers "owner"
    run._read_json = lambda cmd: [  # type: ignore[method-assign]
        {"number": 8, "headRepositoryOwner": {"login": "owner"}},
        {"number": 5, "headRepositoryOwner": {"login": "someone"}},
    ]
    assert run.branch_prs("t/7-thing") == [8]


def test_a_branch_list_at_the_limit_is_not_read_as_complete(tmp_path: Path) -> None:
    from tests.factory.test_runner import make_runner

    shell = _approving_shell([], [])
    run, _ = make_runner(shell, tmp_path)  # type: ignore[arg-type]
    run._read_json = lambda cmd: [{"number": n} for n in range(1000)]  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="list limit"):
        run.branch_prs("t/7-thing")


def test_a_ticket_whose_branch_says_merge_is_audited_not_escalated(tmp_path: Path) -> None:
    from tests.factory.test_runner import make_runner

    shell = _approving_shell([], [], title="T-050 Merge rounding rule")
    run, _ = make_runner(shell, tmp_path)  # type: ignore[arg-type]
    run.poll()
    assert not [c for c in shell.calls if "needs-human" in c]  # type: ignore[attr-defined]
    assert [c for c in shell.calls if c[:2] == ["gh", "api"] and "/reviews" in c[3]]  # type: ignore[attr-defined]


def test_a_pull_request_that_is_gone_after_the_run_is_escalated(tmp_path: Path) -> None:
    from tests.factory.test_runner import make_runner

    shell = _approving_shell([], [])
    run, _ = make_runner(shell, tmp_path)  # type: ignore[arg-type]
    original = run.pr_for_branch
    seen: list[int] = []

    def vanishing(branch: str) -> int | None:
        seen.append(1)
        return original(branch) if len(seen) == 1 else None  # open at the end, gone at audit

    run.pr_for_branch = vanishing  # type: ignore[method-assign]
    run.poll()
    assert [c for c in shell.calls if "needs-human" in c]  # type: ignore[attr-defined]


def test_a_forks_pull_request_is_never_taken_as_the_agents_work(tmp_path: Path) -> None:
    from tests.factory.test_runner import FakeShell, gh_issue, make_runner

    # Only a fork has an open pull request with the branch's name: the run is not done.
    shell = FakeShell([gh_issue(7, "T-007 thing")], pr_after_run=None, fork_pr=99)
    run, _ = make_runner(shell, tmp_path)
    run.poll()
    assert shell.agent_runs == 2  # retried, then escalated
    assert [c for c in shell.calls if "needs-human" in c]


def test_the_repositorys_own_pull_request_is_found_beside_a_forks(tmp_path: Path) -> None:
    from tests.factory.test_runner import FakeShell, gh_issue, make_runner

    shell = FakeShell([gh_issue(7, "T-007 thing")], pr_after_run=8, fork_pr=99)
    run, _ = make_runner(shell, tmp_path)
    assert run.pr_for_branch("t/7-thing") is None  # before the agent runs
    shell.agent_runs = 1
    assert run.pr_for_branch("t/7-thing") == 8
