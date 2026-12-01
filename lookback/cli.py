"""recount: command-line entry points for the lookback.

python -m lookback.cli ledger verify <ledger.jsonl>     (or: make ledger-verify LEDGER=<path>)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lookback.ledger import repair_head, verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lookback.cli")
    groups = parser.add_subparsers(dest="group", required=True)
    ledger = groups.add_parser("ledger", help="the hash-chained ledger")
    ledger_commands = ledger.add_subparsers(dest="command", required=True)
    check = ledger_commands.add_parser("verify", help="re-hash the chain")
    check.add_argument("path", type=Path)
    repair = ledger_commands.add_parser(
        "repair-head", help="re-anchor the head after an interrupted append (chain must verify)"
    )
    repair.add_argument("path", type=Path)
    args = parser.parse_args(argv)

    if args.command == "repair-head":
        try:
            head = repair_head(args.path)
        except ValueError as exc:
            print(f"refused: {exc}")
            return 1
        print(f"head re-anchored at seq {head['seq']}")
        return 0

    broken = verify(args.path)
    if broken is None:
        count = sum(1 for line in args.path.read_text("utf-8").splitlines() if line.strip())
        # The head hash is the external anchor: publish it with the run that wrote the ledger.
        print(f"ok: {count} entries, chain intact")
        return 0
    where = f"line {broken.line}" + (f" (seq {broken.seq})" if broken.seq is not None else "")
    print(f"BROKEN at {where}: {broken.reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
