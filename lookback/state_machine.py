"""The appeal lifecycle as an audited state machine (SPEC 3.3 story 3, 6).

intake -> triage -> reproduce -> fix -> review -> guard -> merged -> lookback -> remedy-proposed
-> closed. Triage may also end at `no-software-error` (the decision was about facts, not the
code). Every move is written to the hash-chained ledger; an illegal move is refused AND written,
so an attempt to skip a step (for example from intake straight to merged) leaves evidence.
"""

from __future__ import annotations

from typing import Any

from lookback.ledger import Ledger

STATES = (
    "intake",
    "triage",
    "reproduce",
    "fix",
    "review",
    "guard",
    "merged",
    "lookback",
    "remedy-proposed",
    "closed",
    "no-software-error",
)

TRANSITIONS: dict[str, frozenset[str]] = {
    "intake": frozenset({"triage"}),
    "triage": frozenset({"reproduce", "no-software-error"}),
    "reproduce": frozenset({"fix"}),
    "fix": frozenset({"review"}),
    "review": frozenset({"fix", "guard"}),
    "guard": frozenset({"fix", "merged"}),
    "merged": frozenset({"lookback"}),
    "lookback": frozenset({"remedy-proposed"}),
    "remedy-proposed": frozenset({"closed"}),
    "closed": frozenset(),
    "no-software-error": frozenset(),
}

# Moves only a person may make: the merge and the remedy approval never come from an agent.
HUMAN_ONLY = frozenset({"merged", "closed"})


class IllegalTransition(ValueError):
    pass


class Appeal:
    """One appeal's state, rebuilt from the ledger, which is the only source of truth."""

    def __init__(self, appeal_id: str, ledger: Ledger) -> None:
        self.appeal_id = appeal_id
        self.ledger = ledger

    @property
    def state(self) -> str | None:
        state = None
        for entry in self.ledger.entries():
            payload = entry["payload"]
            if entry["action"] == "appeal-transition" and payload["appeal"] == self.appeal_id:
                state = payload["to"]
        return state

    def open(self, actor: str, details: dict[str, Any]) -> None:
        if self.state is not None:
            self._refuse(actor, "intake", f"appeal already exists in state {self.state}")
        self.ledger.append(
            actor,
            "appeal-transition",
            {
                "appeal": self.appeal_id,
                "from": None,
                "to": "intake",
                "details": details,
            },
        )

    def move(self, actor: str, to: str, *, human: bool, evidence: dict[str, Any]) -> None:
        current = self.state
        if current is None:
            self._refuse(actor, to, "appeal does not exist")
        assert current is not None
        if to not in TRANSITIONS.get(current, frozenset()):
            self._refuse(actor, to, f"{current} -> {to} is not an allowed move")
        if to in HUMAN_ONLY and not human:
            self._refuse(actor, to, f"only a person may move an appeal to {to}")
        self.ledger.append(actor, "appeal-transition", {
            "appeal": self.appeal_id, "from": current, "to": to, "evidence": evidence,
        })  # fmt: skip

    def _refuse(self, actor: str, to: str, why: str) -> None:
        self.ledger.append(actor, "appeal-refused", {
            "appeal": self.appeal_id, "from": self.state, "to": to, "why": why,
        })  # fmt: skip
        raise IllegalTransition(why)
