"""The appeal state machine allows only listed moves, and logs every refusal."""

from __future__ import annotations

from pathlib import Path

import pytest

from lookback.ledger import Ledger, verify
from lookback.state_machine import TRANSITIONS, Appeal, IllegalTransition

HAPPY = ["triage", "reproduce", "fix", "review", "guard", "merged", "lookback",
         "remedy-proposed", "closed"]  # fmt: skip


@pytest.fixture
def appeal(tmp_path: Path) -> Appeal:
    a = Appeal("A-001", Ledger(tmp_path / "ledger.jsonl"))
    a.open("advocate", {"issue": 1})
    return a


def test_the_full_path_is_allowed_and_recorded(appeal: Appeal) -> None:
    for state in HAPPY:
        appeal.move("person" if state in {"merged", "closed"} else "agent", state,
                    human=state in {"merged", "closed"}, evidence={"step": state})  # fmt: skip
    assert appeal.state == "closed"
    assert verify(appeal.ledger.path) is None
    assert len(appeal.ledger.entries()) == 1 + len(HAPPY)


def test_skipping_to_merged_is_refused_and_logged(appeal: Appeal) -> None:
    with pytest.raises(IllegalTransition):
        appeal.move("agent", "merged", human=False, evidence={})
    last = appeal.ledger.entries()[-1]
    assert last["action"] == "appeal-refused" and last["payload"]["to"] == "merged"
    assert appeal.state == "intake"
    assert verify(appeal.ledger.path) is None


def test_an_agent_cannot_merge_even_from_guard(appeal: Appeal) -> None:
    for state in ["triage", "reproduce", "fix", "review", "guard"]:
        appeal.move("agent", state, human=False, evidence={})
    with pytest.raises(IllegalTransition, match="only a person"):
        appeal.move("agent", "merged", human=False, evidence={})
    assert appeal.ledger.entries()[-1]["action"] == "appeal-refused"


def test_a_no_bug_appeal_ends_at_triage(appeal: Appeal) -> None:
    appeal.move("agent", "triage", human=False, evidence={})
    appeal.move("agent", "no-software-error", human=False, evidence={"reproduction": "passed"})
    with pytest.raises(IllegalTransition):
        appeal.move("agent", "reproduce", human=False, evidence={})


def test_opening_twice_is_refused(appeal: Appeal) -> None:
    with pytest.raises(IllegalTransition):
        appeal.open("advocate", {})


def test_every_state_has_its_moves_declared() -> None:
    targets = {t for moves in TRANSITIONS.values() for t in moves}
    assert targets <= set(TRANSITIONS)
