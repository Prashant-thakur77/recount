"""Autonomy level and proof card for a pull request (SPEC 8.4).

    python -m factory.autonomy --base <merge-base> [--head HEAD] --delta delta.json
        [--compare compare.json] [--e1 e1.json] [--pr-context pr.json] [--out card.md]

Levels, lowest to highest:

- HANDS_OFF: only docs, UI or tests change.
- SUPERVISED: any other path, or a guarded path (`engine/**`, `reference/**`, `lookback/**`,
  `api/auth/**`, `.github/workflows/**`, `evals/answer_keys/**`). A human must approve.
- BLOCKED: a benefit decrease without a `reduces-benefit` issue (or a delta that is missing or
  could not be verified), an agent's change under `evals/answer_keys/**`, or a workflow change
  that removes or weakens an existing job.

Checks run one after another and each can only raise the level, never lower it. `--at-least`
lets the agent or a person start from a higher level; nothing can start lower. The command exits
1 when the level is BLOCKED.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from factory.delta_report import dollars
from factory.github import issue_labels, read_context

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "evals" / "baseline.json"
MARKER = "<!-- recount:proof-card -->"

GUARDED = (
    "engine/",
    "reference/",
    "lookback/",
    "api/auth/",
    ".github/workflows/",
    "evals/answer_keys/",
)
ANSWER_KEYS = "evals/answer_keys/"
WORKFLOWS = ".github/workflows/"
HANDS_OFF_DIRS = ("docs/", "web/", "tests/")
TEST_DIR_NAMES = frozenset({"tests", "test", "__tests__"})
# The gates' own code. A change here only takes effect for later pull requests (CI runs the base
# branch's copy), so a person must review it as a change to the rules, not to the product.
GATE_PATHS = (
    "factory/",
    ".github/workflows/benefit-delta.yml",
    ".github/workflows/repro-first.yml",
    ".github/workflows/ci.yml",
)
AGENT_LABELS = frozenset({"ready-for-agent", "agent-working"})
MAX_PATHS_SHOWN = 25


class Level(IntEnum):
    HANDS_OFF = 0
    SUPERVISED = 1
    BLOCKED = 2

    @property
    def title(self) -> str:
        return self.name.replace("_", "-")


@dataclass
class Assessment:
    """The level so far and why. `raise_to` is the only way to change it, and it never lowers."""

    level: Level = Level.HANDS_OFF
    reasons: list[tuple[Level, str]] = field(default_factory=list)

    def raise_to(self, level: Level, reason: str) -> None:
        self.reasons.append((level, reason))
        if level > self.level:
            self.level = level

    def why(self) -> list[str]:
        """The reasons that set the current level."""
        return [reason for level, reason in self.reasons if level == self.level]


# --- paths --------------------------------------------------------------------------------------


def is_guarded(path: str) -> bool:
    return path.startswith(GUARDED)


def is_hands_off(path: str) -> bool:
    """Docs, UI or tests, outside every guarded path."""
    if is_guarded(path):
        return False
    pure = PurePosixPath(path)
    name = pure.name
    return (
        path.startswith(HANDS_OFF_DIRS)
        or any(part in TEST_DIR_NAMES for part in pure.parts[:-1])
        or (name.startswith("test_") and name.endswith(".py"))
        or name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx"))
        or name.upper().startswith("README")
    )


def check_paths(assessment: Assessment, changed: Iterable[str]) -> None:
    for path in changed:
        if path.startswith(GATE_PATHS):
            assessment.raise_to(
                Level.SUPERVISED,
                f"changes the gates that judge pull requests (`{path}`): review the gate itself",
            )
        if is_guarded(path):
            area = next(g for g in GUARDED if path.startswith(g))
            assessment.raise_to(Level.SUPERVISED, f"touches `{path}` (guarded path `{area}**`)")
        elif not is_hands_off(path):
            assessment.raise_to(Level.SUPERVISED, f"touches `{path}` (not docs, UI or tests)")


# --- benefit delta, answer keys -----------------------------------------------------------------


def check_delta(assessment: Assessment, delta: Mapping[str, Any] | None) -> None:
    if delta is None:
        assessment.raise_to(
            Level.BLOCKED, "no benefit-delta report was produced, so no reduction can be ruled out"
        )
        return
    verdict = delta["verdict"]
    if not verdict["ok"]:
        assessment.raise_to(Level.BLOCKED, f"benefit delta: {verdict['reason']}")
    elif delta.get("totals", {}).get("down"):
        assessment.raise_to(Level.SUPERVISED, f"benefit delta: {verdict['reason']}")


def is_agent(author_is_bot: bool, issue_labels: Mapping[int, set[str]]) -> bool:
    """A bot account, or a PR for a ticket handed to the coding agent."""
    return author_is_bot or any(labels & AGENT_LABELS for labels in issue_labels.values())


def check_answer_keys(assessment: Assessment, changed: Iterable[str], agent: bool) -> None:
    keys = [p for p in changed if p.startswith(ANSWER_KEYS)]
    if keys and agent:
        assessment.raise_to(
            Level.BLOCKED, f"an agent changed answer keys: {', '.join(f'`{p}`' for p in keys)}"
        )


# --- workflows ----------------------------------------------------------------------------------


def _load(text: str | None) -> dict[Any, Any] | None:
    if text is None:
        return None
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    return doc if isinstance(doc, dict) else None


def _triggers(doc: Mapping[Any, Any]) -> dict[str, Any]:
    """Each trigger event with its filters; `event:`, `event: {}` and a list entry all mean
    "no filters" and compare equal."""
    # YAML 1.1 reads the bare key `on` as the boolean True.
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on: {}}
    if isinstance(on, list):
        return {str(event): {} for event in on}
    if not isinstance(on, dict):
        return {}
    return {str(event): config or {} for event, config in on.items()}


def _never(value: Any) -> bool:
    """A `continue-on-error` value that is certainly off: unset, false, or `${{ false }}`."""
    if value is None or value is False:
        return True
    text = re.sub(r"\s+", "", str(value)).lower()
    return text in ("", "false", "${{false}}")


def _newly_ignores_errors(old: Any, new: Any) -> bool:
    """`continue-on-error` changed to a value that may be on. An expression counts as possibly
    on, since it can evaluate to true, so any change away from a certainly-off value, or from
    one expression to another, is caught."""
    return old != new and not _never(new)


def _step_key(step: Mapping[str, Any]) -> str:
    if "run" in step:
        commands = "\n".join(line.strip() for line in str(step["run"]).splitlines() if line.strip())
        return f"run: {commands}"
    if "uses" in step:
        # A new pin of the same action is not a weaker check; a different action is.
        return f"uses: {str(step['uses']).split('@')[0]}"
    return f"step: {step.get('name', '?')}"


# Settings that change how an existing job or step runs. Any change to one of them can skip or
# soften a check (an env var that filters tests, a checkout of another ref), so it counts.
WORKFLOW_SETTINGS = ("env", "defaults")
JOB_SETTINGS = (
    "env", "defaults", "strategy", "container", "services", "timeout-minutes", "runs-on", "needs",
    # A job that calls a reusable workflow: its target and its inputs.
    "uses", "with", "secrets",
)  # fmt: skip
STEP_SETTINGS = ("with", "env", "working-directory", "shell", "timeout-minutes")


def _changed(old: Mapping[str, Any], new: Mapping[str, Any], keys: Iterable[str]) -> list[str]:
    return [key for key in keys if old.get(key) != new.get(key)]


_SHA = re.compile(r"@[0-9a-f]{40}$")


def _pinned(step: Mapping[str, Any]) -> bool:
    return "uses" in step and bool(_SHA.search(str(step["uses"]).split()[0]))


def _steps(job: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    steps = job.get("steps") or []
    return [s for s in steps if isinstance(s, dict)]


def workflow_weakenings(base: Mapping[str, str], head: Mapping[str, str | None]) -> list[str]:
    """Ways the head workflows remove or weaken a job that exists at the base.

    `base` maps each workflow path to its text at the base commit; `head` maps the same paths to
    their text at the head (None when deleted). A removed workflow, trigger or job; a changed
    trigger filter, condition, environment or runner setting; a new `continue-on-error`; and a
    removed, edited or reordered step, step input or command; and an action that was pinned to a
    commit SHA and no longer is, each count: any of them can turn a failing check green. Adding
    jobs or steps does not, and neither does re-pinning the same action to another SHA.
    """
    found: list[str] = []
    for path, base_text in sorted(base.items()):
        old = _load(base_text)
        if old is None:
            continue
        new = _load(head.get(path))
        if new is None:
            found.append(f"`{path}` was removed or no longer parses")
            continue
        for key in _changed(old, new, WORKFLOW_SETTINGS):
            found.append(f"`{path}` changed its workflow-level `{key}`")
        old_on, new_on = _triggers(old), _triggers(new)
        for event, config in old_on.items():
            if event not in new_on:
                found.append(f"`{path}` no longer runs on `{event}`")
            elif new_on[event] != config:
                found.append(f"`{path}` changed its `{event}` trigger filters")
        old_jobs, new_jobs = old.get("jobs") or {}, new.get("jobs") or {}
        for job_id, job in old_jobs.items():
            where = f"`{path}` job `{job_id}`"
            new_job = new_jobs.get(job_id)
            if not isinstance(new_job, dict):
                found.append(f"{where} was removed")
                continue
            if _newly_ignores_errors(
                job.get("continue-on-error"), new_job.get("continue-on-error")
            ):
                found.append(f"{where} now continues on error")
            if new_job.get("if") != job.get("if"):
                found.append(f"{where} changed its `if:` condition")
            for key in _changed(job, new_job, JOB_SETTINGS):
                found.append(f"{where} changed its `{key}`")
            new_steps: dict[str, list[tuple[int, Mapping[str, Any]]]] = {}
            for index, step in enumerate(_steps(new_job)):
                new_steps.setdefault(_step_key(step), []).append((index, step))
            last_index = -1
            for step in _steps(job):
                key = _step_key(step)
                matches = new_steps.get(key)
                label = key.splitlines()[0][:80]
                if not matches:
                    found.append(f"{where} lost or edited the step `{label}`")
                    continue
                index, twin = matches.pop(0)
                # Existing steps keep their order (a rollback moved before the deploy never runs
                # when it should); new steps may go anywhere.
                if index < last_index:
                    found.append(f"{where} moved the step `{label}` earlier")
                last_index = max(last_index, index)
                if _pinned(step) and not _pinned(twin):
                    found.append(f"{where} step `{label}` is no longer pinned to a commit SHA")
                if twin.get("if") != step.get("if"):
                    found.append(f"{where} changed the `if:` of step `{label}`")
                if _newly_ignores_errors(
                    step.get("continue-on-error"), twin.get("continue-on-error")
                ):
                    found.append(f"{where} step `{label}` now continues on error")
                for key in _changed(step, twin, STEP_SETTINGS):
                    found.append(f"{where} changed the `{key}` of step `{label}`")
    return found


def check_workflows(assessment: Assessment, weakenings: Iterable[str]) -> None:
    for weakening in weakenings:
        assessment.raise_to(Level.BLOCKED, f"weakens a required check: {weakening}")


# --- other evidence on the card -----------------------------------------------------------------


def check_evidence(
    assessment: Assessment,
    delta: Mapping[str, Any] | None,
    compare: Mapping[str, Any] | None,
    e1: Mapping[str, Any] | None,
    baseline: Mapping[str, Any] | None,
    expected: Mapping[str, bool] | None = None,
) -> None:
    """Golden, engine-vs-reference and E1 below the bar raise to SUPERVISED; so does a report
    that was asked for (`expected`) but never written."""
    expected = expected or {}
    golden = (delta or {}).get("golden")
    if golden and golden["passed"] != golden["total"]:
        assessment.raise_to(Level.SUPERVISED, f"golden {golden['passed']}/{golden['total']}")
    if golden and golden.get("answers_changed"):
        changed = ", ".join(golden["answers_changed"])
        assessment.raise_to(Level.SUPERVISED, f"changes hand-worked golden answers: {changed}")
    if compare is None and expected.get("compare"):
        assessment.raise_to(Level.SUPERVISED, "no engine-vs-reference report (the run failed)")
    if e1 is None and expected.get("e1"):
        assessment.raise_to(Level.SUPERVISED, "no QC fidelity report (the run failed)")
    if compare and compare.get("disagree"):
        assessment.raise_to(
            Level.SUPERVISED, f"engine vs reference: {compare['disagree']} disagreements"
        )
    if e1 and baseline:
        rate, floor = e1["exact_match_rate"], baseline["exact_match_rate"]
        if rate < floor:
            assessment.raise_to(
                Level.SUPERVISED, f"QC fidelity {rate:.2%} is below the baseline {floor:.2%}"
            )


# --- the card -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Context:
    pr: int | None = None
    tickets: tuple[int, ...] = ()
    changed: tuple[str, ...] = ()
    delta: Mapping[str, Any] | None = None
    compare: Mapping[str, Any] | None = None
    e1: Mapping[str, Any] | None = None
    baseline: Mapping[str, Any] | None = None
    # Reports the run asked for: a missing one means its producer crashed.
    expected: Mapping[str, bool] = field(default_factory=dict)


def assess(
    context: Context,
    weakenings: Iterable[str] = (),
    agent: bool = False,
    at_least: Level = Level.HANDS_OFF,
) -> Assessment:
    """Run every check in order; each can only raise the level."""
    assessment = Assessment()
    if at_least > Level.HANDS_OFF:
        assessment.raise_to(at_least, f"started at {at_least.title} by request")
    check_paths(assessment, context.changed)
    check_delta(assessment, context.delta)
    check_answer_keys(assessment, context.changed, agent)
    check_workflows(assessment, weakenings)
    check_evidence(
        assessment,
        context.delta,
        context.compare,
        context.e1,
        context.baseline,
        context.expected,
    )
    if not assessment.reasons:
        assessment.reasons.append((Level.HANDS_OFF, "docs, UI or tests only"))
    return assessment


def _delta_line(delta: Mapping[str, Any] | None) -> str:
    if delta is None:
        return "Benefit delta: not available"
    if "totals" not in delta:
        return f"Benefit delta: FAILED ({delta['verdict']['reason']})"
    t = delta["totals"]
    up = sum(c["change_cents"] for c in delta["changes"] if c["kind"] == "up")
    down = sum(c["change_cents"] for c in delta["changes"] if c["kind"] == "down")
    return (
        f"Benefit delta ({t['units']:,} units): ↑ {t['up']:,} units ({dollars(up, signed=True)}/mo)"
        f" · ↓ {t['down']:,} units ({dollars(down, signed=True)}/mo)"
        f" · net {dollars(t['total_change_cents'], signed=True)}/mo"
    )


def _checks_line(context: Context) -> str:
    golden = (context.delta or {}).get("golden")
    parts = [f"Golden: {golden['passed']}/{golden['total']}" if golden else "Golden: n/a"]
    if context.compare:
        parts.append(f"Engine vs reference: {context.compare['disagree']} disagreements")
    else:
        parts.append("Engine vs reference: n/a")
    if context.e1 and context.baseline:
        parts.append(
            f"QC fidelity: {context.e1['exact_match_rate']:.2%} "
            f"(baseline {context.baseline['exact_match_rate']:.2%})"
        )
    else:
        parts.append("QC fidelity: n/a")
    return " · ".join(parts)


def render_card(context: Context, assessment: Assessment) -> str:
    title = ["Proof card"]
    if context.pr:
        title.append(f"PR #{context.pr}")
    if context.tickets:
        title.append("ticket " + ", ".join(f"#{n}" for n in context.tickets))
    why = assessment.why()
    shown = list(context.changed[:MAX_PATHS_SHOWN])
    more = len(context.changed) - len(shown)
    paths = ", ".join(f"`{p}`" for p in shown) + (f" and {more} more" if more else "")
    lines = [
        MARKER,
        "```",
        " · ".join(title),
        f"Level: {assessment.level.title}  ({why[0]})",
        _delta_line(context.delta),
        _checks_line(context),
        "```",
        "",
        f"**Level {assessment.level.title}** because:",
        *(f"- {reason}" for reason in why),
        "",
        f"Changed paths ({len(context.changed)}): {paths or 'none'}",
        "",
        "_Levels only go up: a later check can raise the level, never lower it._",
    ]
    return "\n".join(lines) + "\n"


# --- git and the command ------------------------------------------------------------------------


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
    ).stdout


def changed_paths(base: str, head: str) -> list[str]:
    """Every path added, modified or deleted; a rename counts as a delete plus an add."""
    # -z: names are NUL-separated and never quoted, so a non-ASCII path is matched as itself.
    out = _git("diff", "-z", "--no-renames", "--name-only", base, head)
    return [name for name in out.split("\0") if name]


def workflow_texts(base: str, head: str) -> tuple[dict[str, str], dict[str, str | None]]:
    listing = _git("ls-tree", "-z", "-r", "--name-only", base, "--", WORKFLOWS)
    base_texts = {p: _git("show", f"{base}:{p}") for p in listing.split("\0") if p}
    head_texts: dict[str, str | None] = {}
    for path in base_texts:
        try:
            head_texts[path] = _git("show", f"{head}:{path}")
        except subprocess.CalledProcessError:
            head_texts[path] = None
    return base_texts, head_texts


def evidence_from(delta: Mapping[str, Any] | None) -> dict[str, Any]:
    """Engine-vs-reference and QC fidelity as the trusted delta job computed them. A section the
    job attempted but could not produce comes back None and `expected`, so the card says so."""
    if not delta or "totals" not in delta:
        return {"compare": None, "e1": None, "expected": {}}
    evr = delta.get("engine_vs_reference")
    qc = delta.get("qc_fidelity")
    return {
        "compare": None if evr is None or "error" in evr else evr,
        "e1": None if qc is None else qc["head"],
        "expected": {"compare": evr is not None, "e1": True},
    }


def _read_json(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the PR's merge-base commit")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--delta", type=Path, help="factory.delta_report JSON")
    parser.add_argument(
        "--gate-source",
        choices=["base", "pr"],
        default="base",
        help="where the gate code came from; 'pr' is the one-time bootstrap",
    )
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument(
        "--pr-context", type=Path, help="factory.github context JSON (PR, author, linked issues)"
    )
    parser.add_argument("--at-least", choices=[level.name for level in Level], default="HANDS_OFF")
    parser.add_argument("--out", type=Path, help="write the card's markdown here")
    args = parser.parse_args(argv)

    pr = read_context(args.pr_context) or {}
    labels = issue_labels(pr)
    author_is_bot = bool(pr.get("author", {}).get("is_bot"))
    delta = _read_json(args.delta)
    context = Context(
        pr=pr.get("pr"),
        tickets=tuple(labels),
        changed=tuple(changed_paths(args.base, args.head)),
        delta=delta,
        **evidence_from(delta),
        baseline=_read_json(args.baseline),
    )
    at_least = Level[args.at_least]
    assessment = assess(
        context,
        workflow_weakenings(*workflow_texts(args.base, args.head)),
        # Without the PR context or its labels the author is unknown: assume an agent (stricter).
        agent=is_agent(author_is_bot, labels) if pr.get("labels_known", bool(pr)) else True,
        at_least=at_least,
    )
    if args.gate_source == "pr":
        assessment.raise_to(
            Level.SUPERVISED,
            "bootstrap: the base has no gate yet, so this card was made by the PR's own gate "
            "code and is not independent evidence",
        )
    card = render_card(context, assessment)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(card, encoding="utf-8")
    print(card)
    return 1 if assessment.level == Level.BLOCKED else 0


if __name__ == "__main__":
    sys.exit(main())
