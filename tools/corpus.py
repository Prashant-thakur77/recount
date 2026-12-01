"""Seeded synthetic households for comparing independent implementations.

    python -m tools.corpus --seed 20270 --count 10000 > corpus.jsonl

The same seed always gives byte-identical output. Households are synthetic (CONSTRUCTED): they
cover every area, sizes 1 to 22, the edge cases of each test and deduction, and the unknowns
that should produce INCONCLUSIVE.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

PARAMS = Path(__file__).resolve().parents[1] / "engine" / "params" / "fy2027.json"

AREAS = ["contiguous"] * 8 + [
    "guam",
    "virgin_islands",
    "alaska_urban",
    "alaska_rural_1",
    "alaska_rural_2",
    "hawaii",
]


def _money(rng: random.Random, high: int, zero_share: float = 0.3) -> int:
    if rng.random() < zero_share:
        return 0
    # Mix whole dollars and odd cents so every rounding branch is exercised.
    cents = rng.randrange(0, high)
    return cents - cents % 100 if rng.random() < 0.5 else cents


def household(rng: random.Random, index: int) -> dict[str, Any]:
    # Every size from 1 to 22 appears, with small households (the most common) weighted up.
    size = rng.choice([*range(1, 23), 1, 1, 2, 2, 3, 3, 4])
    record: dict[str, Any] = {
        "fiscal_year": 2027,
        "area": rng.choice(AREAS),
        "unit_size": size,
        "elderly_or_disabled_members": rng.choice([0, 0, 0, min(1, size), min(2, size)]),
        "earned_income_cents": _money(rng, 700_000, 0.4),
        "unearned_income_cents": _money(rng, 400_000, 0.5),
        "dependent_care_cents": _money(rng, 120_000, 0.7),
        "medical_expenses_cents": _money(rng, 150_000, 0.6),
        "shelter_costs_cents": _money(rng, 400_000, 0.2),
        "homeless_shelter_deduction": rng.random() < 0.05,
        "assets_cents": rng.choice(
            [None, 0, 0, 150_000, 299_999, 300_000, 300_001, 475_000, 500_000]
        ),
        "categorically_eligible": rng.choice([None, True, False, False]),
    }
    options: dict[str, Any] = {}
    if rng.random() < 0.1:
        record["child_support_paid_cents"] = _money(rng, 80_000, 0.0)
        options["child_support"] = rng.choice(["deduction", "deduction", "exclusion", None])
    if rng.random() < 0.5:
        options["net_30pct_rounding"] = "round_allotment_down"
    if rng.random() < 0.01:
        record["utilities"] = "state_sua"
    if rng.random() < 0.01:
        record["program"] = rng.choice(["mfip", "ssi_cap"])
    if rng.random() < 0.01:
        record["initial_month"] = True
    if rng.random() < 0.01:
        options["income_rounding"] = "state_tanf_procedure"
    return {"id": f"H{index:05d}", "household": record, "options": options}


def _sized(table: dict[str, Any], size: int) -> int:
    by_size: list[int] = table["by_size"]
    if size <= len(by_size):
        return by_size[size - 1]
    return by_size[-1] + (size - len(by_size)) * int(table["each_additional"])


def boundary_households(params_path: Path = PARAMS) -> list[dict[str, Any]]:
    """Households exactly at the gross and net limits and one dollar over, for every income
    area and sizes 1 to 10, so a `>` versus `>=` mistake at either test always shows up."""
    params = json.loads(params_path.read_text(encoding="utf-8"))
    limits = params["income_limits"]
    records: list[dict[str, Any]] = []
    for area in ("contiguous", "alaska_urban", "hawaii"):
        income_area = "alaska" if area.startswith("alaska") else area
        standard = params["standard_deduction"]["areas"][income_area]["by_size"]
        for size in range(1, 11):
            gross_limit = _sized(limits["gross_130_percent"]["areas"][income_area], size)
            net_limit = _sized(limits["net_100_percent"]["areas"][income_area], size)
            std = standard[min(size, len(standard)) - 1]
            # Gross cases carry dependent care equal to (gross limit - net limit), so their net
            # income is under the net limit and only the gross test decides them.
            care = gross_limit - net_limit
            for label, unearned, dependent_care in (
                ("gross-at", gross_limit, care),
                ("gross-over", gross_limit + 100, care),
                ("net-at", net_limit + std, 0),
                ("net-over", net_limit + std + 100, 0),
            ):
                records.append(
                    {
                        "id": f"B-{area}-{size}-{label}",
                        "household": {
                            "fiscal_year": params["fiscal_year"],
                            "area": area,
                            "unit_size": size,
                            "unearned_income_cents": unearned,
                            "dependent_care_cents": dependent_care,
                            "assets_cents": 0,
                            "categorically_eligible": False,
                        },
                        "options": {},
                    }
                )
    return records


def corpus(seed: int, count: int) -> list[dict[str, Any]]:
    """`count` seeded random households followed by the fixed boundary households."""
    rng = random.Random(seed)
    return [household(rng, i) for i in range(count)] + boundary_households()


def render(records: list[dict[str, Any]]) -> bytes:
    return "".join(json.dumps(r, sort_keys=True) + "\n" for r in records).encode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write a seeded synthetic household corpus.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, default=10_000)
    args = parser.parse_args(argv)
    data = render(corpus(args.seed, args.count))
    sys.stdout.buffer.write(data)
    print(f"sha256 {hashlib.sha256(data).hexdigest()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
