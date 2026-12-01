"""T-040: hardening found by E5/E7. Qodo's write commands are closed to the agent, the appeal
prompt names the no-software-error outcome, and the agent never needs VIRTUAL_ENV."""

from __future__ import annotations

from pathlib import Path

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
