"""Run the Python engine and the TypeScript reference on the same households and diff them.

    python -m tools.compare_engines --seed 20270 --count 10000 [--out report.json]

Exits 1 on any disagreement in status, allotment, or net income (for ELIGIBLE results), and
prints the first disagreements. Golden households are always included, and so is a copy of each
homeless corpus household with shelter costs, with its costs verified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml
from recount_engine import Household, Options, Status, calculate

from tools.corpus import corpus, render

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "golden" / "households.yaml"


def golden_records() -> list[dict[str, Any]]:
    cases = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["cases"]
    return [
        {"id": case["id"], "household": case["household"], "options": case.get("options", {})}
        for case in cases
    ]


def verified_variants(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each homeless household with shelter costs again, with its costs verified, so both
    engines are compared on the choice 7 CFR 273.9(d)(6)(i) allows between actual costs and the
    homeless shelter deduction. The seeded corpus itself (and its SHA-256) is unchanged."""
    return [
        {
            **record,
            "id": f"{record['id']}-verified",
            "household": {**record["household"], "shelter_costs_verified": True},
        }
        for record in records
        if record["household"].get("homeless_shelter_deduction")
        and record["household"].get("shelter_costs_cents", 0) > 0
        and "shelter_costs_verified" not in record["household"]
    ]


def engine_outcome(record: dict[str, Any]) -> dict[str, Any]:
    result = calculate(Household(**record["household"]), Options(**record["options"]))
    net = next((line.amount_cents for line in result.lines if line.id == "SNAP.NET_INCOME"), None)
    return {
        "id": record["id"],
        "status": result.status.value,
        "allotment_cents": result.allotment_cents,
        "net_income_cents": net if result.status == Status.ELIGIBLE else None,
    }


def reference_outcomes(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    npx = shutil.which("npx")
    if npx is None:
        raise SystemExit("npx not found: install Node 20+ and run npm ci in reference/")
    completed = subprocess.run(
        [npx, "tsx", "src/cli.ts"],
        cwd=ROOT / "reference",
        input=render(records),
        capture_output=True,
        check=True,
    )
    outcomes = [json.loads(line) for line in completed.stdout.decode().splitlines() if line]
    for outcome in outcomes:
        if outcome["status"] != "ELIGIBLE":
            outcome["net_income_cents"] = None
    return outcomes


def compare(records: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    reference = {o["id"]: o for o in reference_outcomes(records)}
    disagreements = []
    for record in records:
        mine = engine_outcome(record)
        theirs = reference.get(record["id"])
        if theirs != mine:
            disagreements.append({"record": record, "engine": mine, "reference": theirs})
    return len(records) - len(disagreements), disagreements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diff the engine against the reference.")
    parser.add_argument("--seed", type=int, default=20270)
    parser.add_argument("--count", type=int, default=10_000)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    generated = corpus(args.seed, args.count)
    verified = verified_variants(generated)
    records = golden_records() + generated + verified
    agree, disagreements = compare(records)
    statuses: dict[str, int] = {}
    for record in generated:
        status = engine_outcome(record)["status"]
        statuses[status] = statuses.get(status, 0) + 1
    report = {
        "seed": args.seed,
        "corpus_count": args.count,
        "boundary_count": len(generated) - args.count,
        "corpus_sha256": hashlib.sha256(render(generated)).hexdigest(),
        "golden_count": len(records) - len(generated) - len(verified),
        "verified_variant_count": len(verified),
        "compared": len(records),
        "agree": agree,
        "disagree": len(disagreements),
        "engine_status_counts": dict(sorted(statuses.items())),
        "first_disagreements": disagreements[:10],
    }
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(
        text
        if disagreements
        else json.dumps({k: v for k, v in report.items() if k != "first_disagreements"}, indent=2)
    )
    return 1 if disagreements else 0


if __name__ == "__main__":
    sys.exit(main())
