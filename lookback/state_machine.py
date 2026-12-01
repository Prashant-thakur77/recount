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
# What a person's move must point to: the merged pull request, and who merged it.
HUMAN_EVIDENCE = {"merged": ("pr", "merged_by"), "closed": ("approved_by",)}


def is_agent_name(actor: str) -> bool:
    """Names agents and automation use; none of them can ever be on the people list."""
    lowered = actor.lower()
    return lowered.startswith(("agent", "bot", "factory", "lookback")) or lowered.endswith("[bot]")


class IllegalTransition(ValueError):
    pass


class Appeal:
    """One appeal's state, rebuilt from the ledger, which is the only source of truth.

    `people` are the accounts allowed to make the human-only moves (the repository's owners).
    Authority comes from who the actor is, never from a flag the caller sets; the move must also
    name the pull request and the person who merged it, and that person must be the actor.
    The merge itself is enforced by branch protection on GitHub; this records and refuses.
    """

    def __init__(
        self, appeal_id: str, ledger: Ledger, people: frozenset[str] = frozenset()
    ) -> None:
        agents = sorted(p for p in people if is_agent_name(p))
        if agents:
            raise ValueError(f"agent accounts cannot be people: {agents}")
        self.appeal_id = appeal_id
        self.ledger = ledger
        self.people = people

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

    def move(self, actor: str, to: str, *, evidence: dict[str, Any]) -> None:
        current = self.state
        if current is None:
            self._refuse(actor, to, "appeal does not exist")
        assert current is not None
        if to not in TRANSITIONS.get(current, frozenset()):
            self._refuse(actor, to, f"{current} -> {to} is not an allowed move")
        if to in HUMAN_ONLY:
            if actor not in self.people or is_agent_name(actor):
                self._refuse(actor, to, f"only a person may move an appeal to {to}")
            missing = [k for k in HUMAN_EVIDENCE[to] if not evidence.get(k)]
            if missing:
                self._refuse(actor, to, f"a move to {to} must name {', '.join(missing)}")
            signer = evidence.get("merged_by") or evidence.get("approved_by")
            if signer != actor:
                self._refuse(actor, to, f"{signer!r} made that decision, not {actor!r}")
        self.ledger.append(actor, "appeal-transition", {
            "appeal": self.appeal_id, "from": current, "to": to, "evidence": evidence,
        })  # fmt: skip

    def _refuse(self, actor: str, to: str, why: str) -> None:
        self.ledger.append(actor, "appeal-refused", {
            "appeal": self.appeal_id, "from": self.state, "to": to, "why": why,
        })  # fmt: skip
        raise IllegalTransition(why)
