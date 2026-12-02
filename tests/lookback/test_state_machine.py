"""The appeal state machine allows only listed moves, and logs every refusal."""

from __future__ import annotations

from pathlib import Path

import pytest

from lookback.ledger import Ledger, verify
from lookback.state_machine import TRANSITIONS, Appeal, IllegalTransition

APPROVAL = "https://github.com/Prashant-thakur77/recount/issues/40#issuecomment-1"
PULL = "https://github.com/Prashant-thakur77/recount/pull/"
# The fix is two pull requests (engine and reference, never one: AGENTS.md rule 4).
FIX: dict[str, object] = {
    "engine_pr": f"{PULL}24",
    "reference_pr": f"{PULL}27",
    "release": "engine-v9",
}
MERGE: dict[str, object] = {"prs": [24, 27], "merged_by": "owner"}
# What GitHub would answer: 24 and 27 were merged by owner, 25 by someone else; the approval
# comment was written by owner.
GITHUB_MERGES = {"24": "owner", "27": "owner", "25": "someone-else"}
SHA = "ab" * 32  # the remedies file the remedy-proposed move records
PROPOSAL: dict[str, object] = {"remedies_csv_sha256": SHA}
ISSUE = "https://github.com/Prashant-thakur77/recount/issues/40"


LATER = "2999-01-01T00:00:00Z"  # after any proposal a test records


def _said(
    login: str, body: str, on: int = 40, state: str | None = None, at: str | None = LATER
) -> dict[str, object]:
    return {"login": login, "body": body, "on": on, "state": state, "at": at}


C = "https://github.com/Prashant-thakur77/recount/issues/40#issuecomment-"
GITHUB_APPROVALS = {
    APPROVAL: _said("owner", f"Checked the run.\napprove remedies {SHA}\n"),
    f"{C}2": _said("owner", "Thanks, looks good"),  # the person's own comment, not an approval
    f"{C}3": _said("owner", f"approve remedies {'cd' * 32}"),  # approves another file
    f"{C}4": _said("owner", f"approve remedies {SHA}", on=41),  # on another issue
    f"{C}5": _said("someone-else", f"approve remedies {SHA}"),  # written by someone else
    f"{PULL}27#pullrequestreview-6": _said("owner", f"approve remedies {SHA}", 27, "COMMENTED"),
    f"{PULL}27#pullrequestreview-7": _said("owner", f"approve remedies {SHA}", 27, "APPROVED"),
    # written for a preview that published the same file, before the real proposal
    f"{C}8": _said("owner", f"approve remedies {SHA}", at="2000-01-01T00:00:00Z"),
    f"{C}10": _said("owner", f"approve remedies {SHA}", at=None),  # no time to compare
}

HAPPY = ["triage", "reproduce", "fix", "review", "guard", "merged", "lookback",
         "remedy-proposed", "closed"]  # fmt: skip


@pytest.fixture
def appeal(tmp_path: Path) -> Appeal:
    a = Appeal(
        "A-001",
        Ledger(tmp_path / "ledger.jsonl"),
        people=frozenset({"owner"}),
        merged_by=GITHUB_MERGES.get,
        approval=GITHUB_APPROVALS.get,
    )
    a.open("advocate", {"issue": ISSUE})
    return a


def test_the_full_path_is_allowed_and_recorded(appeal: Appeal) -> None:
    evidence: dict[str, dict[str, object]] = {
        "fix": FIX,
        "merged": MERGE,
        "remedy-proposed": PROPOSAL,
        "closed": {"approved_by": "owner", "approval_url": APPROVAL},
    }
    for state in HAPPY:
        actor = "owner" if state in ("merged", "closed") else "agent"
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


def _to_guard(appeal: Appeal, fix: dict[str, object] | None = None) -> None:
    for state in ["triage", "reproduce", "fix", "review", "guard"]:
        named = FIX if fix is None else fix
        appeal.move("agent", state, evidence=named if state == "fix" else {})


@pytest.mark.parametrize(
    ("actor", "evidence", "why"),
    [
        ("agent", {"prs": [24, 27], "merged_by": "agent"}, "only a person"),  # claims it merged
        ("someone-else", {"prs": [24, 27], "merged_by": "someone-else"}, "only a person"),
        ("owner", {"merged_by": "owner"}, "must name prs"),
        ("owner", {"prs": [24, 27], "merged_by": "another"}, "made that decision"),
        ("owner", {"prs": [24], "merged_by": "owner"}, "every one must be merged"),  # half the fix
        ("owner", {"prs": [25], "merged_by": "owner"}, "every one must be merged"),  # another PR
        ("owner", {"prs": "24,27", "merged_by": "owner"}, "every one must be merged"),
        ("owner", {"prs": [24, "27"], "merged_by": "owner"}, "every one must be merged"),
        ("owner", {"prs": [24, True], "merged_by": "owner"}, "every one must be merged"),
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
    ("fix", "prs", "why"),
    [
        ({"engine_pr": f"{PULL}24", "reference_pr": f"{PULL}25"}, [24, 25],
         "GitHub records 'someone-else' as having merged #25"),  # forged name
        ({"engine_pr": f"{PULL}24", "reference_pr": f"{PULL}26"}, [24, 26],
         "GitHub records None as having merged #26"),  # the second PR is still open
    ],
)  # fmt: skip
def test_a_listed_name_is_not_enough_github_must_confirm_every_merge(
    appeal: Appeal, fix: dict[str, object], prs: list[int], why: str
) -> None:
    _to_guard(appeal, fix)
    with pytest.raises(IllegalTransition, match=why):
        appeal.move("owner", "merged", evidence={"prs": prs, "merged_by": "owner"})
    assert appeal.state == "guard"


def test_a_fix_move_that_names_no_pull_request_cannot_be_merged(appeal: Appeal) -> None:
    _to_guard(appeal, {"release": "engine-v9"})
    with pytest.raises(IllegalTransition, match="names no pull request"):
        appeal.move("owner", "merged", evidence={"prs": [24], "merged_by": "owner"})


def test_a_later_fix_move_can_add_a_pull_request_but_never_drop_one(appeal: Appeal) -> None:
    _to_guard(appeal)
    appeal.move("agent", "fix", evidence={"engine_pr": f"{PULL}24"})  # back from guard, one PR
    assert appeal.fix_prs() == [24, 27]
    appeal.move("agent", "review", evidence={})
    appeal.move("agent", "guard", evidence={})
    with pytest.raises(IllegalTransition, match="every one must be merged"):
        appeal.move("owner", "merged", evidence={"prs": [24], "merged_by": "owner"})
    appeal.move("agent", "fix", evidence={"follow_up_pr": f"{PULL}25"})
    assert appeal.fix_prs() == [24, 25, 27]


def _merged(appeal: Appeal) -> None:
    _to_guard(appeal)
    appeal.move("owner", "merged", evidence=MERGE)


def test_confirm_merged_passes_only_while_github_agrees(tmp_path: Path) -> None:
    merges = dict(GITHUB_MERGES)
    a = Appeal("A-004", Ledger(tmp_path / "l.jsonl"), people=frozenset({"owner"}),
               merged_by=merges.get)  # fmt: skip
    a.open("advocate", {})
    _merged(a)
    a.confirm_merged()
    del merges["27"]  # for example the merge was reverted, or the record was never real
    with pytest.raises(IllegalTransition, match="#27"):
        a.confirm_merged()


def test_a_hand_written_merged_entry_does_not_unlock_remedies(appeal: Appeal) -> None:
    # Written straight into the ledger, correctly hashed, by someone who can write the file,
    # naming a fix that GitHub has not merged: the chain verifies, GitHub does not.
    _to_guard(appeal, {"engine_pr": f"{PULL}24", "reference_pr": f"{PULL}26"})
    appeal.ledger.append("owner", "appeal-transition", {
        "appeal": "A-001", "from": "guard", "to": "merged",
        "evidence": {"prs": [24, 26], "merged_by": "owner"},
    })  # fmt: skip
    assert appeal.state == "merged" and verify(appeal.ledger.path) is None
    with pytest.raises(IllegalTransition, match="GitHub records None as having merged #26"):
        appeal.confirm_merged()


def test_a_hand_written_merge_by_an_agent_does_not_unlock_remedies(appeal: Appeal) -> None:
    _to_guard(appeal)
    appeal.ledger.append("agent", "appeal-transition", {
        "appeal": "A-001", "from": "guard", "to": "merged", "evidence": MERGE,
    })  # fmt: skip
    with pytest.raises(IllegalTransition, match="not made by who merged"):
        appeal.confirm_merged()


def test_a_broken_appeal_ledger_does_not_unlock_remedies(appeal: Appeal) -> None:
    _merged(appeal)
    path = appeal.ledger.path
    lines = path.read_text("utf-8").splitlines(keepends=True)
    path.write_text("".join(lines[:1] + lines[2:]), "utf-8")  # one move cut out
    with pytest.raises(IllegalTransition, match="does not verify"):
        appeal.confirm_merged()


def test_a_hand_written_merge_with_malformed_prs_is_refused_not_a_crash(appeal: Appeal) -> None:
    _to_guard(appeal)
    appeal.ledger.append("owner", "appeal-transition", {
        "appeal": "A-001", "from": "guard", "to": "merged",
        "evidence": {"prs": [24, "27"], "merged_by": "owner"},
    })  # fmt: skip
    with pytest.raises(IllegalTransition, match="the fix is"):
        appeal.confirm_merged()


def test_confirm_merged_needs_the_appeal_at_merged(appeal: Appeal) -> None:
    _to_guard(appeal)
    with pytest.raises(IllegalTransition, match="not merged"):
        appeal.confirm_merged()


def _proposed(appeal: Appeal, proposal: dict[str, object] = PROPOSAL) -> None:
    _merged(appeal)
    appeal.move("agent", "lookback", evidence={})
    appeal.move("agent", "remedy-proposed", evidence=proposal)


@pytest.mark.parametrize(
    ("url", "why"),
    [
        (f"{C}9", "GitHub records None"),  # no such comment
        (f"{C}2", "does not contain the line"),  # any other comment by the same person
        (f"{C}3", "does not contain the line"),  # approves a different remedies file
        (f"{C}4", "is on #41"),  # posted somewhere else
        (f"{C}5", "GitHub records 'someone-else'"),
        (f"{PULL}27#pullrequestreview-6", "not an approval"),  # a review that only comments
        (f"{C}8", "is not later than the remedy-proposed move"),
        (f"{C}10", "is not later than the remedy-proposed move"),
    ],
)
def test_a_remedy_approval_must_name_the_proposed_remedies(
    appeal: Appeal, url: str, why: str
) -> None:
    _proposed(appeal)
    with pytest.raises(IllegalTransition, match=why):
        appeal.move("owner", "closed", evidence={"approved_by": "owner", "approval_url": url})
    assert appeal.state == "remedy-proposed"


@pytest.mark.parametrize("url", [APPROVAL, f"{PULL}27#pullrequestreview-7"])
def test_an_approval_of_exactly_the_proposed_remedies_closes_the_appeal(
    appeal: Appeal, url: str
) -> None:
    _proposed(appeal)
    appeal.move("owner", "closed", evidence={"approved_by": "owner", "approval_url": url})
    assert appeal.state == "closed"


def test_an_approval_in_the_same_second_as_the_proposal_is_refused(tmp_path: Path) -> None:
    approvals: dict[str, dict[str, object]] = {}
    a = Appeal("A-005", Ledger(tmp_path / "l.jsonl"), people=frozenset({"owner"}),
               merged_by=GITHUB_MERGES.get, approval=approvals.get)  # fmt: skip
    a.open("advocate", {"issue": ISSUE})
    _proposed(a)
    proposed_at = a.ledger.entries()[-1]["ts"]
    approvals[APPROVAL] = _said("owner", f"approve remedies {SHA}", at=proposed_at)
    with pytest.raises(IllegalTransition, match="not later than"):
        a.move("owner", "closed", evidence={"approved_by": "owner", "approval_url": APPROVAL})


def test_a_proposal_without_a_remedies_hash_cannot_be_approved(appeal: Appeal) -> None:
    _proposed(appeal, proposal={})
    with pytest.raises(IllegalTransition, match="no remedies file hash"):
        appeal.move("owner", "closed", evidence={"approved_by": "owner", "approval_url": APPROVAL})


def test_an_unreachable_github_refuses_the_move(tmp_path: Path) -> None:
    def offline(_: str) -> str | None:
        raise LookupError("no network")

    a = Appeal("A-003", Ledger(tmp_path / "l.jsonl"), people=frozenset({"owner"}),
               merged_by=offline)  # fmt: skip
    a.open("advocate", {})
    _to_guard(a)
    with pytest.raises(IllegalTransition, match="could not confirm"):
        a.move("owner", "merged", evidence=MERGE)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/someone/else/issues/1#issuecomment-1",
        "https://example.com/Prashant-thakur77/recount/issues/1#issuecomment-1",
        "https://github.com/Prashant-thakur77/recount/issues/1",
        # a review exists only on a pull request: this shape is refused, not a crash
        "https://github.com/Prashant-thakur77/recount/issues/1#pullrequestreview-5",
    ],
)
def test_approval_urls_outside_this_repository_are_not_looked_up(url: str) -> None:
    from lookback.state_machine import github_approval

    assert github_approval(url) is None
