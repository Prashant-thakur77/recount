"""Run one engine checkout over JSONL households: `python -I engine_runner.py <engine_dir>`.

Reads `{"id", "household", "options"}` lines on stdin and writes one outcome line per record:
`{"id", "status", "allotment_cents", "net_income_cents", "error"}`. The benefit-delta job starts
this once for the merge-base engine and once for the head engine, so the two versions never share
a process. It imports `recount_engine` from `<engine_dir>` only, and refuses to run if Python
resolved the package anywhere else.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: engine_runner.py <engine_dir>", file=sys.stderr)
        return 2
    engine_dir = Path(argv[0]).resolve()
    sys.path.insert(0, str(engine_dir))
    import recount_engine
    from recount_engine import Household, Options, calculate

    loaded = Path(recount_engine.__file__ or "").resolve()
    if not loaded.is_relative_to(engine_dir):
        print(f"recount_engine loaded from {loaded}, not {engine_dir}", file=sys.stderr)
        return 2

    out = sys.stdout
    for raw in sys.stdin:
        if not raw.strip():
            continue
        record: dict[str, Any] = json.loads(raw)
        outcome: dict[str, Any] = {
            "id": record["id"],
            "status": None,
            "allotment_cents": None,
            "net_income_cents": None,
            "error": None,
        }
        try:
            household = Household.model_validate(record["household"])
            options = Options.model_validate(record.get("options") or {})
            result = calculate(household, options)
        except Exception as exc:  # one bad record must not hide the others' outcomes
            outcome["error"] = f"{type(exc).__name__}: {exc}".splitlines()[0][:300]
        else:
            outcome["status"] = str(result.status.value)
            outcome["allotment_cents"] = result.allotment_cents
            outcome["net_income_cents"] = next(
                (x.amount_cents for x in result.lines if x.id == "SNAP.NET_INCOME"), None
            )
        out.write(json.dumps(outcome) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
