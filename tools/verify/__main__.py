"""Run every repository invariant: `python -m tools.verify [--root PATH]`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tools.verify.checks import run_all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check repository invariants.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    args = parser.parse_args(argv)

    results = run_all(args.root.resolve())
    failed = 0
    for name, violations in results.items():
        status = "ok" if not violations else f"FAIL ({len(violations)})"
        print(f"{name:<20} {status}")
        for violation in violations:
            print(f"  {violation}")
        failed += bool(violations)

    print(f"\n{len(results) - failed}/{len(results)} invariants passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
