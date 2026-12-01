"""recount: command-line entry points for the lookback.

python -m lookback.cli ledger verify <ledger.jsonl> [--anchor <hash>]   (or: make ledger-verify)
python -m lookback.cli ledger repair-head <ledger.jsonl> [--anchor <hash>]

`--anchor` is a head hash kept outside the ledger, such as the `ledger_head.hash` a lookback run
publishes in its lookback.json; verify then also proves that entry is still in the chain.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lookback.ledger import LedgerError, repair_head, verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lookback.cli")
    groups = parser.add_subparsers(dest="group", required=True)
    ledger = groups.add_parser("ledger", help="the hash-chained ledger")
    ledger_commands = ledger.add_subparsers(dest="command", required=True)
    check = ledger_commands.add_parser("verify", help="re-hash the chain")
    check.add_argument("path", type=Path)
    check.add_argument("--anchor", help="a published head hash that must be in the chain")
    repair = ledger_commands.add_parser(
        "repair-head", help="re-anchor the head after an interrupted append (chain must verify)"
    )
    repair.add_argument("path", type=Path)
    repair.add_argument("--anchor", help="a published head hash, needed if the head is missing")
    args = parser.parse_args(argv)

    if args.command == "repair-head":
        try:
            head = repair_head(args.path, anchor=args.anchor)
        except LedgerError as exc:
            print(f"refused: {exc}")
            return 1
        print(f"head re-anchored at seq {head['seq']}")
        return 0

    broken = verify(args.path, anchor=args.anchor)
    if broken is None:
        lines = [line for line in args.path.read_text("utf-8").splitlines() if line.strip()]
        last = json.loads(lines[-1])["hash"] if lines else "-"
        anchored = ", anchor found" if args.anchor else ""
        print(f"ok: {len(lines)} entries, chain intact{anchored}; head hash {last}")
        return 0
    where = f"line {broken.line}" + (f" (seq {broken.seq})" if broken.seq is not None else "")
    print(f"BROKEN at {where}: {broken.reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
