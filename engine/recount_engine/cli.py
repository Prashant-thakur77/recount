"""recount-engine calc <household.json> [--options options.json]: print the result as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from recount_engine.calculate import calculate
from recount_engine.household import Household, Options


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="recount-engine", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    calc = sub.add_parser("calc", help="calculate one household")
    calc.add_argument("household", type=Path)
    calc.add_argument("--options", type=Path)
    args = parser.parse_args(argv)

    try:
        household = Household.model_validate_json(args.household.read_text(encoding="utf-8"))
        options = (
            Options.model_validate_json(args.options.read_text(encoding="utf-8"))
            if args.options
            else Options()
        )
    except (OSError, ValidationError) as exc:
        print(f"invalid input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(calculate(household, options).model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
