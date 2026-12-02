"""The appeal lifecycle as an audited state machine (SPEC 3.3 story 3, 6).

intake -> triage -> reproduce -> fix -> review -> guard -> merged -> lookback -> remedy-proposed
-> closed. Triage may also end at `no-software-error` (the decision was about facts, not the
code). Every move is written to the hash-chained ledger; an illegal move is refused AND written,
so an attempt to skip a step (for example from intake straight to merged) leaves evidence.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
from collections.abc import Callable
from typing import Any

from lookback.ledger import Ledger, verify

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
# What a person's move must point to: every merged fix pull request, and who merged them.
HUMAN_EVIDENCE = {"merged": ("prs", "merged_by"), "closed": ("approved_by", "approval_url")}
REPO = "Prashant-thakur77/recount"
# A comment can sit on an issue or a pull request; a review exists only on a pull request.
APPROVAL_URL = re.compile(
    r"^https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/(?:"
    r"(?:pull|issues)/\d+#issuecomment-(?P<comment>\d+)"
    r"|pull/(?P<number>\d+)#pullrequestreview-(?P<review>\d+))$"
)
PR_URL = re.compile(rf"^https://github\.com/{re.escape(REPO)}/pull/(?P<number>\d+)$")

# A check against GitHub, the source of truth: who merged the PR, who wrote the approval.
Verifier = Callable[[str], str | None]


def _gh_json(path: str) -> Any:
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise LookupError(out.stderr.strip()[:200] or "gh api failed")
    return json.loads(out.stdout)


def github_merged_by(pr: str) -> str | None:
    """The login GitHub records as having merged the pull request, or None if not merged."""
    data = _gh_json(f"repos/{REPO}/pulls/{int(pr)}")
    if not data.get("merged"):
        return None
    login: str | None = (data.get("merged_by") or {}).get("login")
    return login


# What GitHub says about an approval link: who wrote it, its text, the issue or pull request it
# is on, when it was written, and (for a review) its state.
Approval = dict[str, Any]
ApprovalLookup = Callable[[str], Approval | None]
ISSUE_URL = re.compile(rf"^https://github\.com/{re.escape(REPO)}/issues/(?P<number>\d+)$")


def github_approval(url: str) -> Approval | None:
    """The comment or review the approval URL points to, in this repository, or None."""
    match = APPROVAL_URL.match(url)
    if not match or match["repo"] != REPO:
        return None
    if match["comment"]:
        data = _gh_json(f"repos/{REPO}/issues/comments/{match['comment']}")
        on, state = int(str(data.get("issue_url", "/0")).rsplit("/", 1)[1]), None
        # An edited comment counts from its last edit: the text approved is the text now.
        at = data.get("updated_at") or data.get("created_at")
    else:
        data = _gh_json(f"repos/{REPO}/pulls/{match['number']}/reviews/{match['review']}")
        on, state, at = int(match["number"]), data.get("state"), data.get("submitted_at")
    login = (data.get("user") or {}).get("login")
    body = str(data.get("body") or "")
    return {"login": login, "body": body, "on": on, "state": state, "at": at}


def _moment(stamp: object) -> dt.datetime | None:
    """A timezone-aware time from GitHub's or the ledger's ISO 8601 text, or None."""
    if not isinstance(stamp, str):
        return None
    try:
        moment = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def approval_line(remedies_sha256: str) -> re.Pattern[str]:
    """The line a person writes to approve exactly the proposed remedies file."""
    return re.compile(rf"(?im)^\s*approve remedies {re.escape(remedies_sha256)}\s*$")


def is_agent_name(actor: str) -> bool:
    """Names agents and automation use; none of them can ever be on the people list."""
    lowered = actor.lower()
    return lowered.startswith(("agent", "bot", "factory", "lookback")) or lowered.endswith("[bot]")


class IllegalTransition(ValueError):
    pass


def _pr_numbers(value: object) -> list[int] | None:
    """A list of pull request numbers, sorted, or None for anything else."""
    if not isinstance(value, list):
        return None
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in value):
        return None
    return sorted(value)


class Appeal:
    """One appeal's state, rebuilt from the ledger, which is the only source of truth.

    `people` are the accounts allowed to make the human-only moves (the repository's owners).
    A caller's word is never enough: the move must point to evidence on GitHub, and GitHub's own
    record (who merged the pull request; who wrote the approval comment or review) must name
    the actor. If that cannot be checked, the move is refused. The merge itself is enforced by
    branch protection on GitHub; this records only what GitHub confirms.
    """

    def __init__(
        self,
        appeal_id: str,
        ledger: Ledger,
        people: frozenset[str] = frozenset(),
        merged_by: Verifier = github_merged_by,
        approval: ApprovalLookup = github_approval,
    ) -> None:
        agents = sorted(p for p in people if is_agent_name(p))
        if agents:
            raise ValueError(f"agent accounts cannot be people: {agents}")
        self.appeal_id = appeal_id
        self.ledger = ledger
        self._merged_by = merged_by
        self._approval = approval
        self.people = people

    def _transitions(self) -> list[dict[str, Any]]:
        mine = ("appeal-transition", self.appeal_id)
        entries = self.ledger.entries()
        return [e for e in entries if (e["action"], e["payload"].get("appeal")) == mine]

    @property
    def state(self) -> str | None:
        transitions = self._transitions()
        return transitions[-1]["payload"]["to"] if transitions else None

    def fix_prs(self) -> list[int]:
        """Every pull request any `fix` move has named (for example the engine PR and the
        reference PR). The set only grows: a later `fix` move can add a pull request but never
        drop one, so the merge always needs all of them."""
        prs: set[int] = set()
        for entry in self._transitions():
            if entry["payload"]["to"] == "fix":
                evidence = entry["payload"].get("evidence") or {}
                found = (PR_URL.match(v) for v in evidence.values() if isinstance(v, str))
                prs |= {int(m["number"]) for m in found if m}
        return sorted(prs)

    def _github_merges(self, actor: str, prs: list[int]) -> str | None:
        """Why GitHub does not confirm that `actor` merged every one of `prs`, or None."""
        for pr in prs:
            try:
                confirmed = self._merged_by(str(pr))
            except (LookupError, OSError, ValueError, subprocess.SubprocessError) as exc:
                return f"GitHub could not confirm #{pr}: {exc}"
            if confirmed != actor:
                return f"GitHub records {confirmed!r} as having merged #{pr}, not {actor!r}"
        return None

    def confirm_merged(self) -> None:
        """Before anything acts on `merged`: the ledger chain must be intact and GitHub must
        still confirm every merge the `merged` move recorded. A line added to the ledger by hand,
        even a correctly hashed one, cannot stand in for a merge GitHub does not record."""
        broken = verify(self.ledger.path)
        if broken is not None:
            raise IllegalTransition(f"the appeal ledger does not verify: {broken}")
        moves = [e for e in self._transitions() if e["payload"]["to"] == "merged"]
        if self.state != "merged" or not moves:
            raise IllegalTransition(f"appeal {self.appeal_id} is at {self.state!r}, not merged")
        move = moves[-1]
        actor, evidence = move["actor"], move["payload"].get("evidence") or {}
        expected = self.fix_prs()
        if is_agent_name(actor) or evidence.get("merged_by") != actor:
            raise IllegalTransition(f"the merged move was not made by who merged: {actor!r}")
        named = evidence.get("prs")
        if not expected or _pr_numbers(named) != expected:
            raise IllegalTransition(f"the merged move names {named!r}, the fix is {expected}")
        why = self._github_merges(actor, expected)
        if why is not None:
            raise IllegalTransition(why)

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
            if to == "merged":
                expected = self.fix_prs()
                named = evidence["prs"]
                if not expected:
                    self._refuse(actor, to, "the fix move names no pull request to merge")
                if _pr_numbers(named) != expected:
                    self._refuse(actor, to, f"the fix is {expected}: every one must be merged, "
                                 f"the move names {named!r}")  # fmt: skip
                why = self._github_merges(actor, expected)
                if why is not None:
                    self._refuse(actor, to, why)
            else:
                why = self._approval_problem(actor, str(evidence["approval_url"]))
                if why is not None:
                    self._refuse(actor, to, why)
        self.ledger.append(actor, "appeal-transition", {
            "appeal": self.appeal_id, "from": current, "to": to, "evidence": evidence,
        })  # fmt: skip

    def appeal_issue(self) -> int | None:
        """The appeal's own GitHub issue, from its intake."""
        for entry in self._transitions():
            if entry["payload"]["to"] == "intake":
                issue = (entry["payload"].get("details") or {}).get("issue")
                match = ISSUE_URL.match(issue) if isinstance(issue, str) else None
                return int(match["number"]) if match else None
        return None

    def _approval_problem(self, actor: str, url: str) -> str | None:
        """Why the link is not this person's approval of exactly the proposed remedies, or None.

        It must be a comment or an approving review by the actor, on the appeal's issue or one of
        its fix pull requests, written after the `remedy-proposed` move, with the line
        `approve remedies <sha256>` naming the remedies file that move recorded. Any other
        comment by the same person is not enough.
        """
        proposals = [e for e in self._transitions() if e["payload"]["to"] == "remedy-proposed"]
        digest = (
            (proposals[-1]["payload"].get("evidence") or {}).get("remedies_csv_sha256")
            if proposals
            else None
        )
        if not isinstance(digest, str) or not digest:
            return "the remedy-proposed move records no remedies file hash to approve"
        proposed_at = _moment(proposals[-1].get("ts"))
        try:
            found = self._approval(url)
        except (LookupError, OSError, ValueError, subprocess.SubprocessError) as exc:
            return f"GitHub could not confirm it: {exc}"
        login = found.get("login") if found else None
        if found is None or login != actor:
            return f"GitHub records {login!r}, not {actor!r}"
        if found.get("state") not in (None, "APPROVED"):
            return f"the review is {found.get('state')!r}, not an approval"
        targets = {n for n in [self.appeal_issue(), *self.fix_prs()] if n is not None}
        if found.get("on") not in targets:
            where = sorted(targets)
            return (
                f"the approval is on #{found.get('on')}, not on the appeal's issue or fix {where}"
            )
        if not approval_line(digest).search(str(found.get("body", ""))):
            return f"the approval does not contain the line 'approve remedies {digest}'"
        # A preview can publish the same remedies file before the real proposal; an approval
        # written then approved a preview, not the proposal on the appeal's record.
        approved_at = _moment(found.get("at"))
        # Both clocks count whole seconds, so the same second cannot show which came first.
        if proposed_at is None or approved_at is None or approved_at <= proposed_at:
            return (f"the approval ({found.get('at')}) is not later than the remedy-proposed "
                    f"move ({proposals[-1].get('ts')})")  # fmt: skip
        return None

    def _refuse(self, actor: str, to: str, why: str) -> None:
        self.ledger.append(actor, "appeal-refused", {
            "appeal": self.appeal_id, "from": self.state, "to": to, "why": why,
        })  # fmt: skip
        raise IllegalTransition(why)
