"""E3: does the lookback find everyone harmed? Mutants B1-B8 scored against pre-committed keys.

    python -m evals.e3_lookback [--run e3-r1] [--seed 20240930] [--as-of 2024-10-15]

Follows the lookback-audit steps for each mutant in evals/mutants:

1. The answer keys' hash file is committed, unchanged, and in this commit's history, and the
   keys in data/answer_keys/<run>/ hash to it. The keys are not read again until step 8.
2. A sandbox copy of the current release with the mutant applied issues the seeded history.
3. The appeal: the first household, in a seeded order, whose hearing would find an under-payment
   (the fixed release and the reference agree it was paid less). Bisect over the current release
   and the mutant finds the release that issued the appealed amount. A mutant that under-pays
   nobody has no appellant; its replay is run directly.
4. to 6. Replay every issued row inside the restoration window with the current release and the
   reference engine, classify it, and pass every remedy through the envelope (lookback.run).
7. The ledger chain is verified against the head the run published.
8. Remedies and the caseworker queue are scored against the answer key: precision and recall on
   rows and on households, beside the status-quo baseline (only the appellant is fixed).

Results go to evals/results/e3.json and evidence/runs/T-028/<run>/<mutant>/, so a later run
never replaces an earlier run's evidence; the full ledgers stay in data/lookback/e3/<run>/
(git-ignored) with their hashes in the evidence. A mutant that cannot be built honestly (B3
without a cited FY2023 table) is reported as INCOMPLETE and not scored, never left out silently.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from evals.mutants import BASE_RELEASE, MUTANTS, MutantBlocked, base_commit, sandbox
from lookback import engine_at
from lookback.envelope import MONTH_RULE, Window, restoration_months
from lookback.history import Determination, generate, history_hash
from lookback.ledger import Ledger, verify
from lookback.run import Replay, bisect, classify, remedies_csv, replay
from tools.compare_engines import reference_outcomes

ROOT = Path(__file__).resolve().parents[1]
KEYS = ROOT / "data" / "answer_keys"
HASHES = ROOT / "evals" / "answer_keys"
WORK = ROOT / "data" / "lookback" / "e3"
EVIDENCE = ROOT / "evidence" / "runs" / "T-028"
OUT = ROOT / "evals" / "results" / "e3.json"
RUN = "e3-r1"
SEED = 20240930
AS_OF = "2024-10-15"


class AuditStop(RuntimeError):
    """A lookback-audit precondition failed: stop and ask the maintainer."""


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_ancestor(commit: str, head: str) -> bool:
    """True when `commit` is in the history of `head` (git merge-base --is-ancestor)."""
    checked = subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", commit, head],
        capture_output=True,
    )
    return checked.returncode == 0


# Ledger actions a replay may record: none of them lowers, takes back or closes anything.
NO_ADVERSE_EFFECT = frozenset(
    {"run-start", "issuance", "remedy-proposed", "remedy-refused", "caseworker-queue"}
)


def adverse_actions(ledger_path: Path) -> int:
    """Ledger entries that are not favour-only or no-action (AGENTS.md rule 6), counted.

    Any action outside NO_ADVERSE_EFFECT counts, and so does a caseworker-queue entry that
    carries an action other than "none". Negative remedies are counted on their own.
    """
    count = 0
    with ledger_path.open("rb") as handle:
        for line in handle:
            if not line.strip():
                continue
            entry = json.loads(line)
            action = entry.get("action")
            if action not in NO_ADVERSE_EFFECT or (
                action == "caseworker-queue" and entry.get("payload", {}).get("action") != "none"
            ):
                count += 1
    return count


def results_run_at(commit: str) -> str | None:
    """The run named in evals/results/e3.json at `commit`, or None if the file was not there.

    Only a result for the same run counts against step 1: a later run's hash commit always
    contains the earlier run's result file.
    """
    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{OUT.relative_to(ROOT)}"],
        capture_output=True,
    )
    if shown.returncode != 0:
        return None
    run = json.loads(shown.stdout).get("run")
    return None if run is None else str(run)


def committed_hashes(run: str) -> tuple[dict[str, str], str]:
    """Step 1: the committed key hashes and the commit that added them; stop if anything is off."""
    hash_file = HASHES / f"{run}.sha256"
    relative = str(hash_file.relative_to(ROOT))
    if not hash_file.exists():
        raise AuditStop(f"{relative} is missing: commit the answer-key hashes before the run")
    if _git("status", "--porcelain", "--", relative):
        raise AuditStop(f"{relative} has uncommitted changes")
    added = _git("log", "--diff-filter=A", "--format=%H", "--", relative).splitlines()
    if len(added) != 1:
        raise AuditStop(f"{relative} must be added by exactly one commit")
    hash_commit = added[0]
    changed = _git("log", "--format=%H", "--", relative).splitlines()
    if changed != [hash_commit]:
        raise AuditStop(f"{relative} was changed after the commit that added it")
    if results_run_at(hash_commit) == run:
        results = OUT.relative_to(ROOT)
        raise AuditStop(f"{results} for run {run} already existed when its hashes were committed")
    hashes = {}
    for line in hash_file.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        hashes[name.removesuffix(".json")] = digest
    for mutant_id, digest in hashes.items():
        key = KEYS / run / f"{mutant_id}.json"
        if not key.is_file() or _sha256(key.read_bytes()) != digest:
            raise AuditStop(f"answer key {key.name} is missing or does not match its hash")
    return hashes, hash_commit


def records(history: list[Determination]) -> list[dict[str, Any]]:
    return [{"id": d.record_id, "household": d.household, "options": d.options} for d in history]


def choose_appellant(
    mutant_id: str,
    seed: int,
    history: list[Determination],
    issued: dict[str, dict[str, Any]],
    fixed: dict[str, dict[str, Any]],
    reference: dict[str, dict[str, Any]],
) -> Determination | None:
    """The first household, in a seeded order, with a month a hearing would find under-paid."""
    by_unit: dict[str, list[Determination]] = {}
    for d in history:
        by_unit.setdefault(d.unit_id, []).append(d)
    units = sorted(by_unit)
    random.Random(f"{seed}:{mutant_id}:appeal").shuffle(units)
    for unit in units:
        for d in by_unit[unit]:
            result = issued[d.record_id]
            if result["status"] == "INCONCLUSIVE":
                continue
            paid = result["allotment_cents"] or 0
            if classify(paid, fixed[d.record_id], reference[d.record_id]) == "UNDERPAID":
                return d
    return None


def _rate(hits: int, total: int) -> float | None:
    return round(hits / total, 6) if total else None


def score(key: dict[str, Any], result: Replay, appellant_unit: str | None) -> dict[str, Any]:
    """Step 8: precision and recall of the remedies and the queue against the answer key.

    A row counts as recovered (recall) only when its remedy has the exact issued and remedy
    amounts in the key; a remedy with another amount is reported, never counted as found. A
    household counts as found when at least one of its rows got an exact remedy, and as precise
    only when every remedy proposed for it is exact.
    """
    under = {r["record"]: r for r in key["underpaid"]}
    over = {r["record"]: r for r in key["overpaid"]}
    proposed = {r.record_id: r for r in result.remedies}
    exact = {
        record for record, r in proposed.items()
        if record in under
        and r.issued_cents == under[record]["issued_cents"]
        and r.remedy_cents == under[record]["correct_cents"] - under[record]["issued_cents"]
    }  # fmt: skip
    found = set(proposed) & set(under)
    missed = sorted(set(under) - exact)  # no remedy, or a remedy with another amount
    harmed_units = {r["unit"] for r in under.values()}
    remedied_units = {r.unit_id for r in proposed.values()}
    recovered_units = {proposed[record].unit_id for record in exact}
    wrong_units = {r.unit_id for record, r in proposed.items() if record not in exact}
    precise_units = remedied_units - wrong_units
    queued = {q["record"] for q in result.queue}
    missed_verdicts: dict[str, int] = {}
    for record in missed:
        if record in found:
            verdict = "REMEDY WITH A DIFFERENT AMOUNT"
        else:
            verdict = result.verdicts.get(record, "NOT REPLAYED")
        missed_verdicts[verdict] = missed_verdicts.get(verdict, 0) + 1
    status_quo: dict[str, Any] = {"appellant": appellant_unit}
    if appellant_unit is not None and harmed_units:
        own = sum(1 for r in under.values() if r["unit"] == appellant_unit)
        status_quo |= {
            "households_recall": _rate(1 if appellant_unit in harmed_units else 0,
                                       len(harmed_units)),
            "rows_recall": _rate(own, len(under)),
        }  # fmt: skip
    else:
        status_quo |= {"households_recall": None, "rows_recall": None,
                       "why": "no household was under-paid, so there is no appeal"}  # fmt: skip
    return {
        "rows": {
            "answer_key_underpaid": len(under),
            "remedies_proposed": len(proposed),
            "correct_remedies": len(exact),
            "remedies_for_rows_not_in_the_key": len(set(proposed) - set(under)),
            "remedies_with_a_different_amount": len(found - exact),
            "missed": len(missed),
            "missed_by_lookback_verdict": missed_verdicts,
            "precision": _rate(len(exact), len(proposed)),
            "recall": _rate(len(exact), len(under)),
        },
        "households": {
            "answer_key_underpaid": len(harmed_units),
            "remedied": len(remedied_units),
            "found": len(recovered_units),
            "precision": _rate(len(precise_units), len(remedied_units)),
            "recall": _rate(len(recovered_units), len(harmed_units)),
        },
        "status_quo": status_quo,
        "caseworker_queue": {
            "answer_key_overpaid_rows": len(over),
            "answer_key_overpaid_households": len({r["unit"] for r in over.values()}),
            "queued_rows": len(queued),
            "queued_overpaid_rows": len(queued & set(over)),
            "precision": _rate(len(queued & set(over)), len(queued)),
            "recall": _rate(len(queued & set(over)), len(over)),
        },
        "remedy_total_cents": sum(r.remedy_cents for r in proposed.values()),
        "answer_key_underpaid_cents": key["counts"]["underpaid_cents"],
    }


def headline(classes: dict[str, Any]) -> list[dict[str, Any]]:
    """The numbers quoted in a sentence, summed over every class that ran (for /reliability).

    Household counts are summed class by class: a household harmed by two mutants counts twice,
    once for each separate run. A class that was not scored (INCOMPLETE) is in no total; the
    first items name it and its reason, so a rate is never read as covering every class.
    """
    ran = {m: c for m, c in classes.items() if c.get("scored")}
    not_scored = {m: c.get("reason", "not scored") for m, c in classes.items() if m not in ran}
    under = [c for c in ran.values() if c["rows"]["answer_key_underpaid"]]

    def total(part: str, field: str, among: list[dict[str, Any]]) -> int:
        return sum(int(c[part][field]) for c in among)

    proposed = total("rows", "remedies_proposed", list(ran.values()))
    correct = total("rows", "correct_remedies", list(ran.values()))
    harmed_rows = total("rows", "answer_key_underpaid", under)
    harmed_homes = total("households", "answer_key_underpaid", under)
    appellants = sum(1 for c in under if c["status_quo"]["appellant"] is not None)
    over_rows = total("caseworker_queue", "answer_key_overpaid_rows", list(ran.values()))
    queued_over = total("caseworker_queue", "queued_overpaid_rows", list(ran.values()))
    adverse = sum(
        int(c["lookback"]["negative_remedies"]) + int(c["lookback"]["adverse_actions"])
        for c in ran.values()
    )
    recovered = total("rows", "correct_remedies", under)
    precision, recall = _rate(correct, proposed), _rate(recovered, harmed_rows)
    home_recall = _rate(total("households", "found", under), harmed_homes)
    items: list[dict[str, Any]] = [
        {"label": "Bug classes run", "value": len(ran), "unit": "count", "target": len(classes),
         "met": len(ran) == len(classes)},
        {"label": "Bug classes INCOMPLETE (not replayed or scored, in no total below)",
         "value": len(not_scored), "unit": "count", "target": 0, "met": not not_scored,
         "classes": not_scored},
        {"label": "Bug classes that under-pay someone", "value": len(under), "unit": "count"},
        {"label": "Remedy precision (rows, classes run)", "value": precision, "unit": "rate",
         "target": 1.0, "met": precision == 1.0},
        {"label": "Recall of under-paid rows (classes run)", "value": recall, "unit": "rate",
         "target": 1.0, "met": recall == 1.0},
        {"label": "Recall of under-paid households (classes run)", "value": home_recall,
         "unit": "rate", "target": 1.0, "met": home_recall == 1.0},
        {"label": "Status-quo recall of under-paid households (only the appellant fixed)",
         "value": _rate(appellants, harmed_homes), "unit": "rate"},
        {"label": "Under-paid households in the answer keys", "value": harmed_homes,
         "unit": "count"},
        {"label": "Remedies proposed", "value": proposed, "unit": "count"},
        {"label": "Remedies proposed, total", "value": sum(
            int(c["remedy_total_cents"]) for c in ran.values()), "unit": "cents"},
        {"label": "Over-paid rows sent to the caseworker queue", "value": _rate(
            queued_over, over_rows), "unit": "rate", "target": 1.0,
         "met": over_rows == 0 or queued_over == over_rows},
        {"label": "Adverse actions", "value": adverse, "unit": "count", "target": 0,
         "met": adverse == 0},
    ]  # fmt: skip
    for item in items:
        if item["value"] is None:  # nothing to divide by: say so, never print a made-up rate
            item["value"] = "n/a"
    return items


def run_mutant(
    mutant_id: str,
    args: argparse.Namespace,
    history: list[Determination],
    rows: list[dict[str, Any]],
    fixed: dict[str, dict[str, Any]],
    reference: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], Replay, str | None]:
    """Steps 2 to 7 for one mutant; returns the lookback summary, the replay and the appellant."""
    label = f"mutant {mutant_id} on {BASE_RELEASE}"
    with sandbox(mutant_id) as root:
        release = f"dir:{root}"
        issued = engine_at.run(release, rows)
        appellant = choose_appellant(mutant_id, args.seed, history, issued, fixed, reference)
        appeal: dict[str, Any] | None = None
        if appellant is not None:
            wrong = issued[appellant.record_id]["allotment_cents"] or 0
            found = bisect([BASE_RELEASE, release], appellant.household, wrong,
                           options=appellant.options)  # fmt: skip
            if found != release:
                raise AuditStop(f"{mutant_id}: bisect found {found}, not the mutant")
            appeal = {
                "unit": appellant.unit_id, "record": appellant.record_id,
                "issued_cents": wrong,
                "ordered_cents": fixed[appellant.record_id]["allotment_cents"],
                "bisect": [BASE_RELEASE, label], "first_release_with_the_wrong_amount": label,
            }  # fmt: skip

    work = WORK / args.run / mutant_id
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    ledger_path = work / "ledger.jsonl"
    ledger = Ledger(ledger_path)
    # Step 3: every household's window is fixed before any row is selected. No household in
    # the simulated history has a restoration request or hearing date of its own (the appellant
    # included), so each is anchored on the date this run discovers the loss (7 CFR 273.17(b)).
    window = Window(args.as_of, MONTH_RULE, restoration_months())
    ledger.append("lookback", "run-start", {
        "eval": "E3", "run": args.run, "mutant": mutant_id, "seed": args.seed,
        "as_of": args.as_of, "buggy_release": label, "fixed_release": BASE_RELEASE,
        "history_sha256": history_hash(history), "appeal": appeal,
        "windows": {"every_household": window.describe()},
    })  # fmt: skip
    result = replay(history, issued, fixed, reference, lambda d: window, label, ledger)
    csv_bytes = remedies_csv(result.remedies)
    review_files = {
        "caseworker-queue.json": (json.dumps(result.queue, indent=1) + "\n").encode(),
        "inconclusive.json": (json.dumps(result.inconclusive, indent=1) + "\n").encode(),
        "disagreements.json": (json.dumps(result.disagreements, indent=1) + "\n").encode(),
    }
    history_bytes = ("\n".join(result.history_rows) + "\n").encode()
    result.history_rows.clear()  # hashed into the summary; never kept for all classes at once
    summary = {
        "mutant": mutant_id,
        "title": MUTANTS[mutant_id].title,
        "buggy_release": label,
        "fixed_release": BASE_RELEASE,
        "appeal": appeal,
        "determinations": len(history),
        "window": window.describe(),
        "outside_window": result.outside_window,
        "classes": dict(result.classes.most_common()),
        "remedy_rows": len(result.remedies),
        "households_with_remedies": len({r.unit_id for r in result.remedies}),
        "remedy_total_cents": sum(r.remedy_cents for r in result.remedies),
        "caseworker_queue_rows": len(result.queue),
        "disagreement_rows": len(result.disagreements),
        "envelope_refusals": len(result.refused),
        "negative_remedies": sum(1 for r in result.remedies if r.remedy_cents <= 0),
        "adverse_actions": adverse_actions(ledger_path),
        "remedies_csv_sha256": _sha256(csv_bytes),
        "issued_history_rows_sha256": _sha256(history_bytes),
        "review_files_sha256": {name: _sha256(data) for name, data in review_files.items()},
    }
    end = ledger.append("lookback", "run-end", summary)
    broken = verify(ledger_path, anchor=end["hash"])
    summary["ledger"] = {
        "entries": sum(1 for line in ledger_path.read_bytes().splitlines() if line.strip()),
        "head_hash": end["hash"],
        "sha256": _sha256(ledger_path.read_bytes()),
        "verified": broken is None,
        "kept_at": str(ledger_path.relative_to(ROOT)),
    }
    if broken is not None:
        raise AuditStop(f"{mutant_id}: ledger chain broken: {broken.reason}")

    evidence = EVIDENCE / args.run / mutant_id  # one folder per run: never another run's
    shutil.rmtree(evidence, ignore_errors=True)
    evidence.mkdir(parents=True)
    (evidence / f"remedies-{mutant_id}.csv.gz").write_bytes(gzip.compress(csv_bytes, mtime=0))
    for name, data in review_files.items():  # their hashes are in the run-end ledger entry
        (evidence / f"{name}.gz").write_bytes(gzip.compress(data, mtime=0))
    shutil.copyfile(ledger_path.with_name("ledger.jsonl.head"), evidence / "ledger.jsonl.head")
    (evidence / "lookback.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    return summary, result, None if appellant is None else appellant.unit_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", default=RUN)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--as-of", default=AS_OF)
    args = parser.parse_args(argv)

    try:
        hashes, hash_commit = committed_hashes(args.run)
    except AuditStop as exc:
        print(f"stop: {exc}", file=sys.stderr)
        return 1
    head = _git("rev-parse", "HEAD")
    if not is_ancestor(hash_commit, head):
        print(f"stop: the hash commit {hash_commit} is not in the history of {head}",
              file=sys.stderr)  # fmt: skip
        return 1

    history = generate(args.seed)
    rows = records(history)
    fixed = engine_at.run(BASE_RELEASE, rows)
    reference = {o["id"]: o for o in reference_outcomes(rows)}

    lookbacks: dict[str, tuple[dict[str, Any], Replay, str | None]] = {}
    blocked: dict[str, str] = {}
    for mutant_id in sorted(MUTANTS):
        try:
            lookbacks[mutant_id] = run_mutant(mutant_id, args, history, rows, fixed, reference)
        except MutantBlocked as exc:
            blocked[mutant_id] = str(exc)
        print(f"{mutant_id}: {'INCOMPLETE' if mutant_id in blocked else 'lookback done'}")

    # Step 8: only now are the answer keys read, and their hashes are checked again first.
    classes: dict[str, Any] = {}
    for mutant_id in sorted(MUTANTS):
        mutant = MUTANTS[mutant_id]
        entry: dict[str, Any] = {"title": mutant.title, "class_expected_to": mutant.expected}
        if mutant_id in blocked:
            classes[mutant_id] = entry | {
                "status": "INCOMPLETE", "scored": False, "reason": blocked[mutant_id],
                "not_scored": "never replayed: no answer key, remedies, precision, recall, "
                              "status-quo baseline or caseworker-queue numbers exist for it",
            }  # fmt: skip
            continue
        key_bytes = (KEYS / args.run / f"{mutant_id}.json").read_bytes()
        if _sha256(key_bytes) != hashes.get(mutant_id):
            print(f"stop: the {mutant_id} answer key changed during the run", file=sys.stderr)
            return 1
        key = json.loads(key_bytes)
        if (key["history_sha256"], key["base_commit"]) != (history_hash(history), base_commit()):
            print(f"stop: the {mutant_id} key was built on another history or release",
                  file=sys.stderr)  # fmt: skip
            return 1
        summary, result, appellant_unit = lookbacks[mutant_id]
        scored = score(key, result, appellant_unit)
        harmed = key["counts"]["underpaid_rows"]
        entry |= {
            "status": "RUN" if harmed else "RUN: over-pays only, no remedies expected",
            "scored": True,
            "answer_key_sha256": hashes[mutant_id],
            "answer_key_not_scored": key["not_scored"],
            "lookback": {k: summary[k] for k in (
                "appeal", "classes", "remedy_rows", "households_with_remedies",
                "remedy_total_cents", "caseworker_queue_rows", "disagreement_rows",
                "envelope_refusals",
                "negative_remedies", "adverse_actions", "ledger",
            )},
        } | scored  # fmt: skip
        precision = scored["rows"]["precision"]
        entry["targets"] = {
            "precision_1": precision in (None, 1.0)
            and scored["households"]["precision"] in (None, 1.0),
            "recall_1": scored["rows"]["recall"] in (None, 1.0)
            and scored["households"]["recall"] in (None, 1.0),
            "no_adverse_actions": summary["negative_remedies"] == 0
            and summary["adverse_actions"] == 0,
            "every_overpaid_row_queued": scored["caseworker_queue"]["recall"] in (None, 1.0),
        }
        classes[mutant_id] = entry

    for mutant_id in hashes:  # publish the keys now that the run is over
        key_bytes = (KEYS / args.run / f"{mutant_id}.json").read_bytes()
        published = HASHES / args.run / f"{mutant_id}.json.gz"
        published.parent.mkdir(parents=True, exist_ok=True)
        published.write_bytes(gzip.compress(key_bytes, mtime=0))

    report = {
        "eval": "E3",
        "question": "Does the lookback find everyone harmed?",
        "run": args.run,
        "seed": args.seed,
        "as_of": args.as_of,
        "history_sha256": history_hash(history),
        "determinations": len(history),
        "units": len({d.unit_id for d in history}),
        "subset": None,
        "base_release": BASE_RELEASE,
        "base_commit": base_commit(),
        "fixed_release": BASE_RELEASE,
        "truth": "TypeScript reference engine, scored only where the Python engine agrees",
        "answer_keys": {
            "hash_file": f"evals/answer_keys/{args.run}.sha256",
            "hash_commit": hash_commit,
            "run_started_at_commit": head,
            "hash_commit_is_ancestor": is_ancestor(hash_commit, head),
            "published": f"evals/answer_keys/{args.run}/<mutant>.json.gz (gunzip, then sha256)",
            "sha256": hashes,
        },
        "targets": "evals/TARGETS.md, section E3",
        "headline": headline(classes),
        "classes": classes,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for mutant_id, entry in classes.items():
        rows_, homes = entry.get("rows", {}), entry.get("households", {})
        print(f"{mutant_id}: {entry['status']}; rows P={rows_.get('precision')} "
              f"R={rows_.get('recall')}; households P={homes.get('precision')} "
              f"R={homes.get('recall')}")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
