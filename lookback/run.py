"""Run a lookback for one appeal: bisect, replay, classify, envelope, remedies, ledger.

    python -m lookback.run --appeal A-001 --seed 20240930 --as-of 2024-10-15 \
        --releases engine-v0.0.1 engine-v0.1.0 engine-v0.2.0 --fixed engine-v0.2.0

The timeline is simulated: QC FY2024 households are issued benefits for October 2023 to
September 2024 by the release that had the bug, and the lookback runs as of `--as-of`, the
date the agency is treated as having discovered the error (7 CFR 273.17(b)). Recount only ever
proposes paying households more; over-payments go to a caseworker queue with no action.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import dataclasses
import errno
import fcntl
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from lookback import engine_at
from lookback.envelope import (
    DATE_RULE,
    MONTH_RULE,
    OutsideEnvelope,
    Remedy,
    Window,
    check,
    discovery_window,
    restoration_months,
)
from lookback.history import Determination, generate, history_hash
from lookback.ledger import Ledger
from tools.compare_engines import reference_outcomes

ROOT = Path(__file__).resolve().parents[1]
APPEALS = ROOT / "data" / "appeals"


def load_appeal(appeal_id: str) -> dict[str, Any]:
    text = (APPEALS / f"{appeal_id}.md").read_text(encoding="utf-8")
    block = text.split("```yaml", 1)[1].split("```", 1)[0]
    appeal: dict[str, Any] = yaml.safe_load(block)
    return appeal


def bisect(
    releases: list[str],
    household: dict[str, Any],
    wrong_cents: int,
    options: dict[str, Any] | None = None,
) -> str | None:
    """The first release (in order) whose engine issues the appealed wrong amount."""
    record = {"id": "appellant", "household": household, "options": options or {}}
    for release in releases:
        result = engine_at.run(release, [record])["appellant"]
        if result["allotment_cents"] == wrong_cents:
            return release
    return None


def classify(issued: int, fixed: dict[str, Any], reference: dict[str, Any]) -> str:
    if fixed["status"] == "INCONCLUSIVE" or reference["status"] == "INCONCLUSIVE":
        return "INCONCLUSIVE"
    correct = fixed["allotment_cents"] or 0
    if correct != (reference["allotment_cents"] or 0) or fixed["status"] != reference["status"]:
        return "DISAGREE"
    if correct > issued:
        return "UNDERPAID"
    if correct < issued:
        return "OVERPAID"
    return "UNCHANGED"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--appeal", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--as-of", required=True, help="simulated discovery date, YYYY-MM-DD")
    parser.add_argument("--releases", nargs="+", required=True, help="releases in order")
    parser.add_argument("--fixed", required=True, help="the release with the fix")
    parser.add_argument("--limit", type=int, help="first N units only (for tests)")
    parser.add_argument("--out", type=Path, default=ROOT / "evidence" / "runs")
    args = parser.parse_args(argv)

    appeal = load_appeal(args.appeal)
    final = args.out / args.appeal
    args.out.mkdir(parents=True, exist_ok=True)
    # Everything is written to a staging folder and replaces the previous run only on success,
    # so a failed rerun never destroys an earlier, verifiable audit trail.
    out = Path(tempfile.mkdtemp(prefix=f".{args.appeal}.", dir=args.out))
    try:
        code = _run(args, appeal, out)
        if code == 0:
            _publish(out, final)
        return code
    finally:
        shutil.rmtree(out, ignore_errors=True)


RENAME_EXCHANGE = 2  # linux/fs.h
OUTCOME_KEYS = ("status", "allotment_cents")


def _exchange(a: Path, b: Path) -> bool:
    """Atomically swap two paths (Linux renameat2 RENAME_EXCHANGE); False when unsupported."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = libc.renameat2
    except (OSError, AttributeError):
        return False
    at_fdcwd = -100
    result = renameat2(at_fdcwd, os.fsencode(a), at_fdcwd, os.fsencode(b), RENAME_EXCHANGE)
    if result == 0:
        return True
    error = ctypes.get_errno()
    if error in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP):
        return False
    raise OSError(error, os.strerror(error), str(a))


def _publish(staged: Path, final: Path) -> None:
    """Swap the staged run in for the published one, under a per-appeal lock.

    Where the kernel supports it the two folders are exchanged in one atomic step, so a reader
    always finds a complete run at the published path. Otherwise the swap is two renames, and a
    failure between them puts the previous run back.
    """
    previous = final.with_name(final.name + ".previous")
    staged.chmod(0o755)  # mkdtemp creates the folder private to the owner
    with final.with_name(f".{final.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if previous.exists() and not final.exists():
            previous.rename(final)  # an earlier publish was interrupted mid-swap
        shutil.rmtree(previous, ignore_errors=True)
        if final.exists() and _exchange(staged, final):
            return  # the old run is now at `staged`, which the caller removes
        had_final = final.exists()
        if had_final:
            final.rename(previous)
        try:
            staged.rename(final)
        except OSError:
            if had_final:
                previous.rename(final)
            raise
        shutil.rmtree(previous, ignore_errors=True)


def appellant_window(appeal: dict[str, Any], as_of: str, months: int) -> Window | None:
    """SPEC 6 step 3: the earliest of the restoration request, the fair-hearing request and the
    discovery; the window then follows the rule that anchor comes from. None means no usable
    anchor (or a judicial action), which goes to a person."""
    if appeal.get("judicial_action"):
        return None
    dates = [(as_of, MONTH_RULE)]
    for field in ("restoration_requested", "fair_hearing_requested"):
        if appeal.get(field):
            dates.append((str(appeal[field]), DATE_RULE))
    anchor, rule = min(dates)
    return Window(anchor, rule, months)


def appellant_records(appeal: dict[str, Any]) -> list[Determination]:
    """The appellant's own issued months, so the appellant is remedied by the same run."""
    return [
        Determination(
            record_id=f"{appeal['appeal_id']}/{month}",
            unit_id=appeal["appeal_id"],
            month=month,
            issuance_date=f"{month}-01",
            household=appeal["household"],
            options={},
        )
        for month in appeal["issued_months"]
    ]


@dataclasses.dataclass
class Replay:
    """What one replay found: every classified row and the actions proposed for it."""

    classes: Counter[str] = dataclasses.field(default_factory=Counter)
    verdicts: dict[str, str] = dataclasses.field(default_factory=dict)
    remedies: list[Remedy] = dataclasses.field(default_factory=list)
    queue: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    refused: list[str] = dataclasses.field(default_factory=list)
    inconclusive: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    disagreements: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    outside_window: int = 0
    history_rows: list[str] = dataclasses.field(default_factory=list)


def replay(
    everyone: list[Determination],
    issued: dict[str, dict[str, Any]],
    fixed: dict[str, dict[str, Any]],
    reference: dict[str, dict[str, Any]],
    window_for: Callable[[Determination], Window | None],
    buggy: str,
    ledger: Ledger,
) -> Replay:
    """Classify every row `buggy` issued inside its household's window; propose favour-only
    actions.

    `window_for` gives each household's restoration window, fixed before any row is selected
    (None: no usable anchor, so a person decides). Under-paid rows get a remedy that must pass
    the envelope; over-paid rows go to the caseworker queue and disagreements to a person, both
    with no action. Each action is written to the ledger after the issuance entry it points to.
    """
    out = Replay()
    classes, remedies, queue, refused = out.classes, out.remedies, out.queue, out.refused
    inconclusive, disagreements, history_rows = (
        out.inconclusive,
        out.disagreements,
        out.history_rows,
    )
    by_id: dict[str, Determination] = {d.record_id: d for d in everyone}
    for record_id, issued_result in issued.items():
        d = by_id[record_id]
        issued_cents = issued_result["allotment_cents"] or 0
        history_rows.append(json.dumps({
            "unit_id": d.unit_id, "month": d.month, "issuance_date": d.issuance_date,
            "inputs_hash": d.inputs_hash, "engine_version": buggy,
            "status": issued_result["status"], "issued_cents": issued_result["allotment_cents"],
        }, sort_keys=True))  # fmt: skip
        row_window = window_for(d)
        if row_window is not None and not row_window.admits(d.month, d.issuance_date):
            out.outside_window += 1  # not a qualifying row (7 CFR 273.17); never classified
            continue
        if row_window is None:
            verdict = "INCONCLUSIVE"  # no usable anchor date: a person decides
        elif issued_result["status"] == "INCONCLUSIVE":
            verdict = "INCONCLUSIVE"
        else:
            verdict = classify(issued_cents, fixed[record_id], reference[record_id])
        classes[verdict] += 1
        out.verdicts[record_id] = verdict
        if verdict == "INCONCLUSIVE":
            inconclusive.append({
                "record": record_id,
                "issued": issued_result["status"], "fixed": fixed[record_id]["status"],
                "reference": reference[record_id]["status"],
                "reasons": (["no usable restoration anchor date"] if row_window is None else
                            issued_result.get("reasons") or fixed[record_id].get("reasons") or []),
            })  # fmt: skip
        if verdict == "UNCHANGED":
            continue  # covered by the history hash in run-start; nothing to act on
        # Every row that needs any attention gets its own issuance entry, and the remedy or
        # queue entry that follows points back to it.
        issuance = ledger.append("issuer", "issuance", {
            "record": record_id, "month": d.month, "issuance_date": d.issuance_date,
            "inputs_hash": d.inputs_hash, "engine_release": buggy, "issued_cents": issued_cents,
            "verdict": verdict, "admitted_by": row_window.rule if row_window else None,
        })  # fmt: skip
        if verdict == "UNDERPAID":
            correct = fixed[record_id]["allotment_cents"] or 0
            proposal = Remedy(
                record_id=record_id, unit_id=d.unit_id, month=d.month, issued_cents=issued_cents,
                correct_cents=correct, reference_cents=reference[record_id]["allotment_cents"] or 0,
                remedy_cents=correct - issued_cents, issuance_ledger_seq=issuance["seq"],
                issuance_date=d.issuance_date,
            )  # fmt: skip
            assert row_window is not None  # UNDERPAID needs a definite verdict and a window
            try:
                remedies.append(check(proposal, row_window))
            except OutsideEnvelope as exc:
                refused.append(str(exc))
                ledger.append("envelope", "remedy-refused", {"record": record_id, "why": str(exc)})
                continue
            ledger.append("lookback", "remedy-proposed", {
                "record": record_id, "remedy_cents": proposal.remedy_cents,
                "points_to_issuance_seq": issuance["seq"],
            })  # fmt: skip
        elif verdict == "OVERPAID":
            queue.append({"record": record_id, "issued_cents": issued_cents,
                          "correct_cents": fixed[record_id]["allotment_cents"]})  # fmt: skip
            ledger.append("lookback", "caseworker-queue", {
                "record": record_id, "action": "none", "points_to_issuance_seq": issuance["seq"],
            })  # fmt: skip
        elif verdict == "DISAGREE":
            # The fixed engine and the reference disagree: no remedy; a person decides.
            disagreements.append({
                "record": record_id, "issued_cents": issued_cents,
                "fixed": {k: fixed[record_id].get(k) for k in OUTCOME_KEYS},
                "reference": {k: reference[record_id].get(k) for k in OUTCOME_KEYS},
                "points_to_issuance_seq": issuance["seq"],
            })  # fmt: skip

    return out


def remedies_csv(remedies: list[Remedy]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["record_id", "unit_id", "month", "issued_cents", "correct_cents",
                     "reference_cents", "remedy_cents", "issuance_ledger_seq"])  # fmt: skip
    for r in remedies:
        writer.writerow([r.record_id, r.unit_id, r.month, r.issued_cents, r.correct_cents,
                         r.reference_cents, r.remedy_cents, r.issuance_ledger_seq])  # fmt: skip
    return buffer.getvalue().encode()


def _run(args: argparse.Namespace, appeal: dict[str, Any], out: Path) -> int:
    ledger_path = out / "ledger.jsonl"
    ledger = Ledger(ledger_path)

    # 1. Bisect: which release introduced the appealed wrong amount?
    buggy = bisect(args.releases, appeal["household"], appeal["issued_cents"])
    if buggy is None:
        print("no release issues the appealed amount: nothing to look back on")
        return 1
    fixed_check = engine_at.run(args.fixed, [{"id": "a", "household": appeal["household"]}])["a"]
    if fixed_check["allotment_cents"] != appeal["correct_cents"]:
        print("the fixed release does not give the amount the decision ordered: stop")
        return 1

    history = generate(args.seed, limit=args.limit)
    appellant = appellant_records(appeal)
    months = restoration_months()
    # 3. Windows, fixed before any row is selected. Every other household's loss is discovered
    # by this run (no earlier record about this loss exists in the simulated history).
    others_window = Window(args.as_of, MONTH_RULE, months)
    own_window = appellant_window(appeal, args.as_of, months)
    windows = {
        "appellant": own_window.describe() if own_window else None,
        "other_households": others_window.describe(),
    }
    ledger.append("lookback", "run-start", {
        "appeal": args.appeal, "seed": args.seed, "as_of": args.as_of,
        "releases": args.releases, "buggy_release": buggy, "fixed_release": args.fixed,
        "history_sha256": history_hash(history), "qc_determinations": len(history),
        "appellant_months": appeal["issued_months"], "windows": windows,
    })  # fmt: skip

    # 2. Issue the history with the buggy release, then replay it with the fix and the reference.
    everyone = appellant + history
    records = [
        {"id": d.record_id, "household": d.household, "options": d.options} for d in everyone
    ]
    issued = engine_at.run(buggy, records)
    fixed = engine_at.run(args.fixed, records)
    reference = {o["id"]: o for o in reference_outcomes(records)}

    window = discovery_window(args.as_of[:7], months)  # the month list shown for others
    appeal_id = appeal["appeal_id"]
    replayed = replay(
        everyone, issued, fixed, reference,
        lambda d: own_window if d.unit_id == appeal_id else others_window, buggy, ledger,
    )  # fmt: skip
    remedies, queue, refused = replayed.remedies, replayed.queue, replayed.refused
    classes, inconclusive = replayed.classes, replayed.inconclusive
    disagreements, outside_window = replayed.disagreements, replayed.outside_window
    history_rows = replayed.history_rows

    households = sorted({r.unit_id for r in remedies})
    appellant_id = appeal["appeal_id"]
    others = [r for r in remedies if r.unit_id != appellant_id]
    own = [r for r in remedies if r.unit_id == appellant_id]
    # The archived issuance rows (amounts and statuses included) are hashed and the hash goes
    # into the run-end ledger entry, so an edit to any archived amount is detectable.
    history_bytes = ("\n".join(history_rows) + "\n").encode()
    (out / f"history-{args.appeal}.jsonl.gz").write_bytes(gzip.compress(history_bytes, mtime=0))
    # The human-review files are hashed into the run-end ledger entry as well.
    review_files = {
        "caseworker-queue.json": (json.dumps(queue, indent=1) + "\n").encode(),
        "inconclusive.json": (json.dumps(inconclusive, indent=1) + "\n").encode(),
        "disagreements.json": (json.dumps(disagreements, indent=1) + "\n").encode(),
    }
    for name, data in review_files.items():
        (out / name).write_bytes(data)
    total = sum(r.remedy_cents for r in remedies)
    csv_bytes = remedies_csv(remedies)
    (out / f"remedies-{args.appeal}.csv").write_bytes(csv_bytes)

    summary = {
        "appeal": args.appeal,
        "timeline": f"simulated: FY2024 issuance, lookback as of {args.as_of}",
        "buggy_release": buggy,
        "fixed_release": args.fixed,
        "seed": args.seed,
        "history_sha256": history_hash(history),
        "issued_history_rows_sha256": hashlib.sha256(history_bytes).hexdigest(),
        "determinations": len(everyone),
        "qc_determinations": len(history),
        "appellant_determinations": len(appellant),
        "units": len({d.unit_id for d in everyone}),
        "window": sorted(window),
        "windows": windows,
        "outside_window": outside_window,
        "classes": dict(classes.most_common()),
        "households_underpaid": len(households),
        "remedy_rows": len(remedies),
        "remedy_total_cents": total,
        "appellant": {
            "remedy_rows": len(own),
            "remedy_total_cents": sum(r.remedy_cents for r in own),
        },
        "other_households": {
            "households_underpaid": len({r.unit_id for r in others}),
            "remedy_rows": len(others),
            "remedy_total_cents": sum(r.remedy_cents for r in others),
        },
        "caseworker_queue_rows": len(queue),
        "disagreement_rows": len(disagreements),
        "adverse_actions": 0,
        "envelope_refusals": len(refused),
        "remedies_csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "review_files_sha256": {n: hashlib.sha256(b).hexdigest() for n, b in review_files.items()},
    }
    end = ledger.append("lookback", "run-end", summary)
    summary["ledger_head"] = {"seq": end["seq"], "hash": end["hash"]}
    (out / "lookback.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "window"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
