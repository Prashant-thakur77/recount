"""E3 answer keys: which (unit, month) rows each mutant truly under-paid, computed before the run.

    python -m evals.answer_key [--run e3-r1] [--seed 20240930] [--check]

For every mutant in evals/mutants, the mutant engine (a sandbox copy of the base release with
the bug applied) issues the seeded 12-month QC FY2024 history. Each row is then compared with the
truth: the TypeScript reference engine's amount, accepted only when the Python engine at the
base release (`engine-v0.2.0`, extracted from git, never the working tree's `engine/`) agrees
with it in status and amount. Pinning the Python engine to the release the lookback replays with
means a later edit to `engine/` cannot move the truth or split the key from the lookback. A row
is under-paid when the truth is more than what the mutant issued, over-paid when it is less.
Rows the mutant cannot settle are counted as not scored; rows where the truth is INCONCLUSIVE or
the two correct engines disagree are listed as contested, so a remedy proposed for one of them
is reported, never silently dropped.

This module shares no code with the lookback: it imports only the history generator (the shared
input data, whose hash goes into every key so the run can check it replayed the same history)
and runs the engines with its own child process. The keys are written to
data/answer_keys/<run>/ (git-ignored) and their SHA-256 values to evals/answer_keys/<run>.sha256,
which is committed before any E3 lookback runs. `--check` regenerates the keys and fails unless
they hash to the committed values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from evals.mutants import BASE_RELEASE, MUTANTS, MutantBlocked, base_commit, release, sandbox
from lookback.history import Determination, generate, history_hash
from tools.compare_engines import reference_outcomes

ROOT = Path(__file__).resolve().parents[1]
KEYS = ROOT / "data" / "answer_keys"
HASHES = ROOT / "evals" / "answer_keys"
RUN = "e3-r1"
SEED = 20240930  # the published seed of the lookback history (Makefile `lookback`)

_RUNNER = """
import json, sys
sys.path.insert(0, sys.argv[1])
import recount_engine
assert recount_engine.__file__.startswith(sys.argv[1]), recount_engine.__file__
from recount_engine import Household, Options, calculate
for line in sys.stdin:
    record = json.loads(line)
    result = calculate(Household(**record["household"]), Options(**record["options"]))
    print(json.dumps([record["id"], result.status.value, result.allotment_cents]))
"""


def records(history: list[Determination]) -> list[dict[str, Any]]:
    return [{"id": d.record_id, "household": d.household, "options": d.options} for d in history]


def issue(engine_root: Path, rows: list[dict[str, Any]]) -> dict[str, tuple[str, int | None]]:
    """(status, allotment) per record from the engine tree under `engine_root`."""
    completed = subprocess.run(
        [sys.executable, "-I", "-c", _RUNNER, str(engine_root / "engine")],
        input="".join(json.dumps(r) + "\n" for r in rows),
        capture_output=True,
        text=True,
        check=True,
        cwd=engine_root,
    )
    out: dict[str, tuple[str, int | None]] = {}
    for line in completed.stdout.splitlines():
        record_id, status, cents = json.loads(line)
        out[record_id] = (status, cents)
    return out


def python_truth(rows: list[dict[str, Any]]) -> dict[str, tuple[str, int | None]]:
    """(status, allotment) per record from the Python engine at BASE_RELEASE, not `engine/`."""
    with release(BASE_RELEASE) as root:
        return issue(root, rows)


def reference_truth(rows: list[dict[str, Any]]) -> dict[str, tuple[str, int | None]]:
    return {o["id"]: (o["status"], o["allotment_cents"]) for o in reference_outcomes(rows)}


def amount(status: str, cents: int | None) -> int:
    """What a determination issues: nothing when ineligible."""
    return 0 if status == "INELIGIBLE" else int(cents or 0)


def score_rows(
    history: list[Determination],
    issued: dict[str, tuple[str, int | None]],
    python: dict[str, tuple[str, int | None]],
    reference: dict[str, tuple[str, int | None]],
) -> dict[str, Any]:
    underpaid: list[dict[str, Any]] = []
    overpaid: list[dict[str, Any]] = []
    not_scored = {"mutant_inconclusive": 0, "truth_inconclusive": 0, "engines_disagree": 0}
    contested: list[dict[str, Any]] = []  # rows the correct engines cannot settle, listed
    for d in history:
        mutant_status, mutant_cents = issued[d.record_id]
        if mutant_status == "INCONCLUSIVE":
            not_scored["mutant_inconclusive"] += 1
            continue
        ref, py = reference[d.record_id], python[d.record_id]
        was = amount(mutant_status, mutant_cents)
        why = None
        if "INCONCLUSIVE" in (ref[0], py[0]):
            why = "truth_inconclusive"
        elif ref[0] != py[0] or amount(*ref) != amount(*py):
            why = "engines_disagree"
        if why is not None:
            not_scored[why] += 1
            contested.append({
                "record": d.record_id, "unit": d.unit_id, "month": d.month, "why": why,
                "issued_cents": was, "reference": list(ref), "python": list(py),
            })  # fmt: skip
            continue
        truth = amount(*ref)
        if truth == was:
            continue
        row = {
            "record": d.record_id, "unit": d.unit_id, "month": d.month,
            "issued_cents": was, "correct_cents": truth,
        }  # fmt: skip
        (underpaid if truth > was else overpaid).append(row)
    return {
        "underpaid": underpaid,
        "overpaid": overpaid,
        "not_scored": not_scored,
        "contested": contested,
        "counts": {
            "rows": len(history),
            "underpaid_rows": len(underpaid),
            "underpaid_households": len({r["unit"] for r in underpaid}),
            "underpaid_cents": sum(r["correct_cents"] - r["issued_cents"] for r in underpaid),
            "overpaid_rows": len(overpaid),
            "overpaid_households": len({r["unit"] for r in overpaid}),
        },
    }


def canonical(key: dict[str, Any]) -> bytes:
    return (json.dumps(key, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(run: str, seed: int, limit: int | None = None) -> dict[str, bytes | str]:
    """Every mutant's answer key as canonical JSON bytes, or the reason it could not be built."""
    history = generate(seed, limit=limit)
    rows = records(history)
    python, reference = python_truth(rows), reference_truth(rows)
    keys: dict[str, bytes | str] = {}
    for mutant_id, mutant in MUTANTS.items():
        try:
            with sandbox(mutant_id) as root:
                issued = issue(root, rows)
        except MutantBlocked as exc:
            keys[mutant_id] = str(exc)
            continue
        key = {
            "run": run, "mutant": mutant_id, "title": mutant.title,
            "base_release": BASE_RELEASE, "base_commit": base_commit(),
            "seed": seed, "limit": limit, "history_sha256": history_hash(history),
            "truth": "TypeScript reference engine, scored only where the Python engine agrees",
            **score_rows(history, issued, python, reference),
        }  # fmt: skip
        keys[mutant_id] = canonical(key)
    return keys


def hash_lines(keys: dict[str, bytes | str]) -> str:
    """sha256sum format, so `sha256sum -c` works from the key folder."""
    return "".join(
        f"{sha256(data)}  {mutant_id}.json\n"
        for mutant_id, data in sorted(keys.items())
        if isinstance(data, bytes)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", default=RUN)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--check", action="store_true", help="fail unless keys match the hashes")
    args = parser.parse_args(argv)

    keys = build(args.run, args.seed)
    for mutant_id, data in keys.items():
        if isinstance(data, bytes):
            print(f"{mutant_id}: {json.dumps(json.loads(data)['counts'])}")
        else:
            print(f"{mutant_id}: not built: {data}")
    lines = hash_lines(keys)
    hash_file = HASHES / f"{args.run}.sha256"
    relative = hash_file.relative_to(ROOT)
    committed = hash_file.read_text(encoding="utf-8") if hash_file.exists() else None
    # Nothing is written unless the new keys match the recorded hashes (or none are recorded
    # yet), so a failed check never replaces the keys an earlier run was scored against.
    if committed is not None and committed != lines:
        print(f"answer keys do not match {relative}; nothing written", file=sys.stderr)
        return 1
    if args.check and committed is None:
        print(f"{relative} is missing: nothing to check against", file=sys.stderr)
        return 1
    folder = KEYS / args.run
    folder.mkdir(parents=True, exist_ok=True)
    for mutant_id, data in keys.items():
        if isinstance(data, bytes):
            (folder / f"{mutant_id}.json").write_bytes(data)
    if committed is None:
        HASHES.mkdir(parents=True, exist_ok=True)
        hash_file.write_text(lines, encoding="utf-8")
        print(f"wrote {relative}")
    else:
        print(f"answer keys match {relative}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
