"""Autonomy levels (SPEC 8.4): which change gets which level, and levels only go up."""

from __future__ import annotations

from typing import Any

import pytest

from factory import autonomy
from factory.autonomy import (
    Assessment,
    Context,
    Level,
    assess,
    is_agent,
    is_guarded,
    is_hands_off,
    render_card,
    workflow_weakenings,
)


def _delta(
    down: int = 0, ok: bool = True, reason: str = "no household gets less"
) -> dict[str, Any]:
    return {
        "totals": {"units": 10, "up": 1, "down": down, "unchanged": 9 - down,
                   "undetermined": 0, "total_change_cents": 100 - 500 * down},
        "changes": [{"kind": "up", "change_cents": 100}]
        + [{"kind": "down", "change_cents": -500}] * down,
        "golden": {"passed": 18, "total": 18, "failed": []},
        "verdict": {"ok": ok, "reason": reason},
    }  # fmt: skip


def _level(*changed: str, **kwargs: Any) -> Level:
    delta = kwargs.pop("delta", _delta())
    return assess(Context(changed=changed, delta=delta), **kwargs).level


@pytest.mark.parametrize(
    "path",
    [
        "docs/SPEC.md",
        "web/src/App.tsx",
        "tests/factory/test_autonomy.py",
        "api/tests/test_x.py",
        "tools/test_helpers.py",
        "web/e2e/journey.spec.ts",
        "README.md",
    ],
)
def test_docs_ui_and_tests_are_hands_off(path: str) -> None:
    assert is_hands_off(path) and not is_guarded(path)
    assert _level(path) == Level.HANDS_OFF


@pytest.mark.parametrize(
    "path",
    [
        "engine/recount_engine/deductions.py",
        "engine/tests/test_engine_golden.py",
        "reference/test/shelter.test.ts",
        "lookback/replay.py",
        "api/auth/keys.py",
        ".github/workflows/ci.yml",
        "evals/answer_keys/B1.sha256",
    ],
)
def test_guarded_paths_are_supervised(path: str) -> None:
    assert is_guarded(path) and not is_hands_off(path)
    assert _level(path) == Level.SUPERVISED


@pytest.mark.parametrize(
    "path",
    [
        "AGENTS.md",
        "factory/delta_report.py",
        "tools/verify/checks.py",
        "Makefile",
        "evidence/runs/T-025/review.md",
    ],
)
def test_anything_else_is_supervised(path: str) -> None:
    assert not is_hands_off(path)
    assert _level("docs/x.md", path) == Level.SUPERVISED


def test_an_unlabelled_drop_in_any_allotment_is_blocked() -> None:
    delta = _delta(down=1, ok=False, reason="1 household(s) get less")
    assert _level("docs/x.md", delta=delta) == Level.BLOCKED


def test_a_labelled_decrease_needs_a_human() -> None:
    delta = _delta(down=1, ok=True, reason="1 household(s) get less; #40 carries it")
    assert _level("docs/x.md", delta=delta) == Level.SUPERVISED


def test_a_missing_or_failed_delta_report_is_blocked() -> None:
    assert _level("docs/x.md", delta=None) == Level.BLOCKED
    failed = {"error": "boom", "verdict": {"ok": False, "reason": "could not be computed"}}
    assert _level("docs/x.md", delta=failed) == Level.BLOCKED
    card = render_card(Context(changed=("docs/x.md",), delta=failed), assess(Context(delta=failed)))
    assert "Benefit delta: FAILED (could not be computed)" in card


def test_an_agent_changing_answer_keys_is_blocked() -> None:
    assert _level("evals/answer_keys/B1.sha256", agent=True) == Level.BLOCKED
    assert _level("evals/answer_keys/B1.sha256", agent=False) == Level.SUPERVISED


def test_who_counts_as_an_agent() -> None:
    assert is_agent(True, {})
    assert is_agent(False, {31: {"feature", "ready-for-agent"}})
    assert is_agent(False, {31: {"agent-working"}})
    assert not is_agent(False, {31: {"feature"}})


def test_a_weakened_workflow_is_blocked() -> None:
    assert _level(".github/workflows/ci.yml", weakenings=["job `unit` was removed"]) == (
        Level.BLOCKED
    )


def test_the_level_only_goes_up() -> None:
    assessment = Assessment()
    assessment.raise_to(Level.BLOCKED, "first")
    assessment.raise_to(Level.HANDS_OFF, "later, lower")
    assessment.raise_to(Level.SUPERVISED, "later, lower")
    assert assessment.level == Level.BLOCKED and assessment.why() == ["first"]


def test_a_requested_floor_is_kept_and_cannot_lower() -> None:
    assert _level("docs/x.md", at_least=Level.SUPERVISED) == Level.SUPERVISED
    assert _level("engine/x.py", at_least=Level.HANDS_OFF) == Level.SUPERVISED


def test_evidence_below_the_bar_raises_to_supervised() -> None:
    context = Context(
        changed=("docs/x.md",),
        delta=_delta(),
        compare={"disagree": 3},
        e1={"exact_match_rate": 0.95},
        baseline={"exact_match_rate": 0.963704},
    )
    assessment = assess(context)
    assert assessment.level == Level.SUPERVISED
    assert any("disagreements" in r for r in assessment.why())
    assert any("below the baseline" in r for r in assessment.why())


CI = """
name: ci
on:
  pull_request:
  push:
    branches: [main]
jobs:
  unit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@aaaa # v4
      - run: make setup
      - run: make test
  lint:
    runs-on: ubuntu-latest
    steps:
      - run: make lint
"""


def _weak(head: str | None) -> list[str]:
    return workflow_weakenings({".github/workflows/ci.yml": CI}, {".github/workflows/ci.yml": head})


def test_an_unchanged_or_strengthened_workflow_is_not_weaker() -> None:
    assert _weak(CI) == []
    stronger = CI + "  e2e:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make e2e\n"
    assert _weak(stronger) == []
    assert _weak(CI.replace("checkout@aaaa", "checkout@bbbb")) == []
    assert (
        _weak(CI.replace("      - run: make test", "      - run: make test\n      - run: x")) == []
    )
    assert _weak(CI.replace("  pull_request:\n", "  pull_request: {}\n")) == []


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (None, "was removed or no longer parses"),
        (CI.replace("  lint:", "  lint-renamed:"), "job `lint` was removed"),
        (CI.replace("      - run: make test\n", ""), "lost or edited the step `run: make test`"),
        (CI.replace("make test", "make test || true"), "lost or edited the step `run: make test`"),
        (CI.replace("  push:\n    branches: [main]\n", ""), "no longer runs on `push`"),
        (CI.replace("branches: [main]", "branches: [nothing]"), "changed its `push` trigger"),
        (
            CI.replace("  unit:\n    runs-on", "  unit:\n    continue-on-error: true\n    runs-on"),
            "job `unit` now continues on error",
        ),
        (
            CI.replace("  unit:\n    runs-on", "  unit:\n    if: false\n    runs-on"),
            "job `unit` changed its `if:` condition",
        ),
        (
            CI.replace("      - run: make test", "      - run: make test\n        if: false"),
            "changed the `if:` of step `run: make test`",
        ),
        (
            CI.replace(
                "      - run: make test", "      - run: make test\n        continue-on-error: true"
            ),
            "step `run: make test` now continues on error",
        ),
        (
            CI.replace("      - run: make test", "      - run: make test\n        env: {X: y}"),
            "changed the `env` of step `run: make test`",
        ),
        (
            CI.replace("checkout@aaaa # v4", "checkout@aaaa # v4\n        with: {ref: main}"),
            "changed the `with` of step `uses: actions/checkout`",
        ),
        (
            CI.replace("  unit:\n    runs-on", "  unit:\n    env: {SKIP: '1'}\n    runs-on"),
            "job `unit` changed its `env`",
        ),
        ("env: {SKIP: '1'}\n" + CI, "changed its workflow-level `env`"),
    ],
)
def test_each_way_to_weaken_a_workflow_is_found(head: str | None, expected: str) -> None:
    found = _weak(head)
    assert any(expected in item for item in found), found


def test_the_card_shows_level_delta_and_checks() -> None:
    context = Context(
        pr=42,
        tickets=(31,),
        changed=("engine/recount_engine/deductions.py", "docs/x.md"),
        delta=_delta(),
        compare={"disagree": 0},
        e1={"exact_match_rate": 0.963704},
        baseline={"exact_match_rate": 0.963704},
    )
    card = render_card(context, assess(context))
    assert card.startswith("<!-- recount:proof-card -->")
    assert "Proof card · PR #42 · ticket #31" in card
    assert "Level: SUPERVISED  (touches `engine/recount_engine/deductions.py`" in card
    assert "↑ 1 units (+$1.00/mo) · ↓ 0 units ($0.00/mo)" in card
    assert "Golden: 18/18 · Engine vs reference: 0 disagreements" in card
    assert "QC fidelity: 96.37% (baseline 96.37%)" in card
    assert "Changed paths (2)" in card


def test_a_report_that_was_asked_for_but_never_written_is_not_hands_off() -> None:
    context = Context(changed=("docs/x.md",), delta=_delta(), expected={"compare": True})
    assessment = assess(context)
    assert assessment.level == Level.SUPERVISED
    assert assessment.why() == ["no engine-vs-reference report (the run failed)"]
    assert assess(Context(changed=("docs/x.md",), delta=_delta())).level == Level.HANDS_OFF


REUSABLE = """
on: pull_request
jobs:
  checks:
    uses: ./.github/workflows/checks.yml
    with:
      strict: true
"""


def test_a_reusable_workflow_job_cannot_be_repointed_or_softened() -> None:
    def weak(head: str) -> list[str]:
        return workflow_weakenings({"w.yml": REUSABLE}, {"w.yml": head})

    assert weak(REUSABLE) == []
    assert any("changed its `uses`" in x for x in weak(REUSABLE.replace("checks.yml", "noop.yml")))
    assert any("changed its `with`" in x for x in weak(REUSABLE.replace("true", "false")))


PINNED = """
on: push
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
      - run: ./deploy.sh
      - run: ./smoke.sh
      - run: ./rollback.sh
        if: failure()
"""


def _weak_deploy(head: str) -> list[str]:
    return workflow_weakenings({"d.yml": PINNED}, {"d.yml": head})


def test_moving_an_existing_step_earlier_is_weaker() -> None:
    moved = PINNED.replace(
        "      - run: ./deploy.sh\n", "      - run: ./rollback.sh\n        if: failure()\n"
        "      - run: ./deploy.sh\n", 1
    ).replace("      - run: ./smoke.sh\n      - run: ./rollback.sh\n        if: failure()\n",
              "      - run: ./smoke.sh\n")  # fmt: skip
    assert any("moved the step" in x for x in _weak_deploy(moved))
    added = PINNED.replace(
        "      - run: ./deploy.sh\n", "      - run: ./lint.sh\n      - run: ./deploy.sh\n"
    )
    assert _weak_deploy(added) == []


def test_an_action_that_loses_its_sha_pin_is_weaker() -> None:
    repinned = PINNED.replace("11d5960a326750d5838078e36cf38b85af677262", "a" * 40)
    assert _weak_deploy(repinned) == []
    floating = PINNED.replace("11d5960a326750d5838078e36cf38b85af677262", "main")
    assert any("no longer pinned" in x for x in _weak_deploy(floating))


@pytest.mark.parametrize(
    ("old", "new", "weaker"),
    [
        ("${{ false }}", "true", True),
        ("false", "${{ github.event_name == 'push' }}", True),
        ("${{ false }}", "false", False),
        ("true", "true", False),
        ("${{ github.event_name == 'push' }}", "true", True),
        ("true", "false", False),
    ],
)
def test_continue_on_error_expressions(old: str, new: str, weaker: bool) -> None:
    def job(value: str) -> str:
        return CI.replace(
            "  unit:\n    runs-on", f"  unit:\n    continue-on-error: {value}\n    runs-on"
        )

    found = workflow_weakenings({"ci.yml": job(old)}, {"ci.yml": job(new)})
    assert any("now continues on error" in x for x in found) is weaker


def test_a_change_to_the_gates_says_so() -> None:
    assessment = assess(Context(changed=("factory/delta_report.py",), delta=_delta()))
    assert assessment.level == Level.SUPERVISED
    assert any("changes the gates" in reason for reason in assessment.why())


def test_changed_golden_answers_need_a_human() -> None:
    delta = _delta()
    delta["golden"] = {"passed": 17, "total": 18, "failed": ["G04"], "answers_changed": ["G04"]}
    why = assess(Context(changed=("docs/x.md",), delta=delta)).why()
    assert "changes hand-worked golden answers: G04" in why and "golden 17/18" in why


def test_card_evidence_comes_from_the_trusted_delta() -> None:
    delta = _delta()
    delta["engine_vs_reference"] = {"compared": 10, "disagree": 0}
    delta["qc_fidelity"] = {"base": {"exact_match_rate": 0.9}, "head": {"exact_match_rate": 0.96}}
    found = autonomy.evidence_from(delta)
    assert found["compare"] == {"compared": 10, "disagree": 0}
    assert found["e1"] == {"exact_match_rate": 0.96}
    delta["engine_vs_reference"] = {"error": "RuntimeError: reference failed"}
    found = autonomy.evidence_from(delta)
    assert found["compare"] is None and found["expected"]["compare"] is True
    level = assess(Context(changed=("docs/x.md",), delta=delta, **found)).level
    assert level == Level.SUPERVISED


def test_changed_paths_keep_non_ascii_names(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, ...]] = []

    def fake_git(*args: str) -> str:
        seen.append(args)
        return "evals/answer_keys/caf\u00e9.sha256\0docs/x.md\0"

    monkeypatch.setattr(autonomy, "_git", fake_git)
    paths = autonomy.changed_paths("a", "b")
    assert paths == ["evals/answer_keys/caf\u00e9.sha256", "docs/x.md"]
    assert "-z" in seen[0]
    assert _level(*paths, agent=True) == Level.BLOCKED
