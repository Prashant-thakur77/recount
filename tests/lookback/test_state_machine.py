"""The appeal state machine allows only listed moves, and logs every refusal."""

from __future__ import annotations

from pathlib import Path

import pytest

from lookback.ledger import Ledger, verify
from lookback.state_machine import TRANSITIONS, Appeal, IllegalTransition

APPROVAL = "https://github.com/Prashant-thakur77/recount/issues/40#issuecomment-1"
# What GitHub would answer: PR 24 was merged by owner; the approval comment was written by owner.
GITHUB_MERGES = {"24": "owner", "25": "someone-else"}
GITHUB_APPROVALS = {APPROVAL: "owner"}

HAPPY = ["triage", "reproduce", "fix", "review", "guard", "merged", "lookback",
         "remedy-proposed", "closed"]  # fmt: skip


@pytest.fixture
def appeal(tmp_path: Path) -> Appeal:
    a = Appeal(
        "A-001",
        Ledger(tmp_path / "ledger.jsonl"),
        people=frozenset({"owner"}),
        merged_by=GITHUB_MERGES.get,
        approval_author=GITHUB_APPROVALS.get,
    )
    a.open("advocate", {"issue": 1})
    return a


def test_the_full_path_is_allowed_and_recorded(appeal: Appeal) -> None:
    evidence: dict[str, dict[str, object]] = {
        "merged": {"pr": 24, "merged_by": "owner"},
        "closed": {"approved_by": "owner", "approval_url": APPROVAL},
    }
    for state in HAPPY:
        actor = "owner" if state in evidence else "agent"
        appeal.move(actor, state, evidence=evidence.get(state, {"step": state}))
    assert appeal.state == "closed"
    assert verify(appeal.ledger.path) is None
    assert len(appeal.ledger.entries()) == 1 + len(HAPPY)


def test_skipping_to_merged_is_refused_and_logged(appeal: Appeal) -> None:
    with pytest.raises(IllegalTransition):
        appeal.move("agent", "merged", evidence={})
    last = appeal.ledger.entries()[-1]
    assert last["action"] == "appeal-refused" and last["payload"]["to"] == "merged"
    assert appeal.state == "intake"
    assert verify(appeal.ledger.path) is None


def test_an_agent_cannot_merge_even_from_guard(appeal: Appeal) -> None:
    for state in ["triage", "reproduce", "fix", "review", "guard"]:
        appeal.move("agent", state, evidence={})
    with pytest.raises(IllegalTransition, match="only a person"):
        appeal.move("agent", "merged", evidence={})
    assert appeal.ledger.entries()[-1]["action"] == "appeal-refused"


def test_a_no_bug_appeal_ends_at_triage(appeal: Appeal) -> None:
    appeal.move("agent", "triage", evidence={})
    appeal.move("agent", "no-software-error", evidence={"reproduction": "passed"})
    with pytest.raises(IllegalTransition):
        appeal.move("agent", "reproduce", evidence={})


def test_opening_twice_is_refused(appeal: Appeal) -> None:
    with pytest.raises(IllegalTransition):
        appeal.open("advocate", {})


def test_every_state_has_its_moves_declared() -> None:
    targets = {t for moves in TRANSITIONS.values() for t in moves}
    assert targets <= set(TRANSITIONS)


def _to_guard(appeal: Appeal) -> None:
    for state in ["triage", "reproduce", "fix", "review", "guard"]:
        appeal.move("agent", state, evidence={})


@pytest.mark.parametrize(
    ("actor", "evidence", "why"),
    [
        ("agent", {"pr": 24, "merged_by": "agent"}, "only a person"),  # claims to have merged
        ("someone-else", {"pr": 24, "merged_by": "someone-else"}, "only a person"),
        ("owner", {"merged_by": "owner"}, "must name pr"),
        ("owner", {"pr": 24, "merged_by": "another"}, "made that decision"),
    ],
)
def test_human_only_moves_need_a_listed_person_and_the_merge_evidence(
    appeal: Appeal, actor: str, evidence: dict[str, object], why: str
) -> None:
    _to_guard(appeal)
    with pytest.raises(IllegalTransition, match=why):
        appeal.move(actor, "merged", evidence=evidence)
    assert appeal.state == "guard"
    assert appeal.ledger.entries()[-1]["action"] == "appeal-refused"


@pytest.mark.parametrize("name", ["agent-runner", "claude[bot]", "factory", "Bot-1"])
def test_agent_accounts_cannot_be_listed_as_people(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="agent accounts"):
        Appeal("A-002", Ledger(tmp_path / "l.jsonl"), people=frozenset({"owner", name}))


@pytest.mark.parametrize(
    ("evidence", "why"),
    [
        ({"pr": 25, "merged_by": "owner"}, "GitHub records 'someone-else'"),  # forged name
        ({"pr": 26, "merged_by": "owner"}, "GitHub records None"),  # not merged at all
    ],
)
def test_a_listed_name_is_not_enough_github_must_confirm_the_merge(
    appeal: Appeal, evidence: dict[str, object], why: str
) -> None:
    _to_guard(appeal)
    with pytest.raises(IllegalTransition, match=why):
        appeal.move("owner", "merged", evidence=evidence)
    assert appeal.state == "guard"


def test_a_remedy_approval_must_be_a_real_comment_by_the_actor(appeal: Appeal) -> None:
    for state in ["triage", "reproduce", "fix", "review", "guard"]:
        appeal.move("agent", state, evidence={})
    appeal.move("owner", "merged", evidence={"pr": 24, "merged_by": "owner"})
    appeal.move("agent", "lookback", evidence={})
    appeal.move("agent", "remedy-proposed", evidence={})
    forged = "https://github.com/Prashant-thakur77/recount/issues/40#issuecomment-2"
    with pytest.raises(IllegalTransition, match="GitHub records None"):
        appeal.move("owner", "closed", evidence={"approved_by": "owner", "approval_url": forged})
    appeal.move("owner", "closed", evidence={"approved_by": "owner", "approval_url": APPROVAL})
    assert appeal.state == "closed"


def test_an_unreachable_github_refuses_the_move(tmp_path: Path) -> None:
    def offline(_: str) -> str | None:
        raise LookupError("no network")

    a = Appeal("A-003", Ledger(tmp_path / "l.jsonl"), people=frozenset({"owner"}),
               merged_by=offline)  # fmt: skip
    a.open("advocate", {})
    _to_guard(a)
    with pytest.raises(IllegalTransition, match="could not confirm"):
        a.move("owner", "merged", evidence={"pr": 24, "merged_by": "owner"})


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/someone/else/issues/1#issuecomment-1",
        "https://example.com/Prashant-thakur77/recount/issues/1#issuecomment-1",
        "https://github.com/Prashant-thakur77/recount/issues/1",
    ],
)
def test_approval_urls_outside_this_repository_are_not_looked_up(url: str) -> None:
    from lookback.state_machine import github_approval_author

    assert github_approval_author(url) is None
