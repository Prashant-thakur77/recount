"""Run the engine exactly as it was at a git tag or commit, in its own process.

    python -m lookback.engine_at engine-v0.1.0 < households.jsonl > results.jsonl

Input lines: {"id", "household", "options"}. Output lines: {"id", "status", "allotment_cents"},
plus "ignored_fields" when the release predates a household fact it was given.
The release's engine package, parameters and registry are extracted with `git archive` into a
cache directory named by the commit, and imported from there in a child process, so two engine
versions never share a Python process.

`dir:<path>` in place of a tag runs an engine tree already on disk with the same layout (an E3
mutant sandbox from evals/mutants). Git refs cannot contain ":", so the two never collide.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "lookback" / "engines"
EXTRACT = ("engine/recount_engine", "engine/params", "regs/registry.yaml")

# Household facts added after the first tagged release. A release that predates one cannot be
# told it (its Household forbids unknown fields), so it is left out for that release only, which
# is what the release would have issued at the time, and reported as `ignored_fields`.
# shelter_costs_verified: T-013, 7 CFR 273.9(d)(6)(i).
NEWER_FIELDS = ("shelter_costs_verified",)

_RUNNER = """
import json, sys
sys.path.insert(0, sys.argv[1])  # the extracted release comes before anything installed
import recount_engine
assert recount_engine.__file__.startswith(sys.argv[1]), recount_engine.__file__
from recount_engine import Household, Options, calculate
newer = set(json.loads(sys.argv[2]))
for line in sys.stdin:
    if not line.strip():
        continue
    record = json.loads(line)
    household = record["household"]
    ignored = sorted(k for k in household if k in newer and k not in Household.model_fields)
    household = {k: v for k, v in household.items() if k not in ignored}
    result = calculate(Household(**household), Options(**record.get("options", {})))
    out = {"id": record["id"], "status": str(result.status.value),
           "allotment_cents": result.allotment_cents,
           "reasons": list(result.inconclusive_reasons),
           "if_costs_verified_allotment_cents": getattr(
               result, "if_costs_verified_allotment_cents", None)}
    if ignored:
        out["ignored_fields"] = ignored
    sys.stdout.write(json.dumps(out) + "\\n")
"""


def resolve(ref: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", f"{ref}^{{commit}}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def extract(ref: str) -> Path:
    """The engine at `ref`, extracted once into data/lookback/engines/<commit>/."""
    commit = resolve(ref)
    target = CACHE / commit
    if (target / "engine" / "recount_engine" / "__init__.py").exists():
        return target
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "--format=tar", commit, *EXTRACT],
        check=True,
        capture_output=True,
    ).stdout
    CACHE.mkdir(parents=True, exist_ok=True)
    partial = Path(tempfile.mkdtemp(prefix=f".{commit}.", dir=CACHE))  # unique per caller
    try:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(partial, filter="data")
        try:
            partial.rename(target)
        except OSError:
            if not (target / "engine" / "recount_engine" / "__init__.py").exists():
                raise  # a real failure, not another run finishing the same extraction first
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return target


DIR_PREFIX = "dir:"


def engine_root(ref: str) -> Path:
    """The engine tree for `ref`: an extracted release, or the folder named by `dir:<path>`."""
    if not ref.startswith(DIR_PREFIX):
        return extract(ref)
    root = Path(ref.removeprefix(DIR_PREFIX)).resolve()
    if not (root / "engine" / "recount_engine" / "__init__.py").is_file():
        raise FileNotFoundError(f"no engine tree at {root}")
    return root


def run(ref: str, records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Results by record id from the engine at `ref` (a tag, a commit or `dir:<path>`)."""
    root = engine_root(ref)
    payload = "".join(json.dumps(r) + "\n" for r in records)
    completed = subprocess.run(
        [sys.executable, "-I", "-c", _RUNNER, str(root / "engine"), json.dumps(NEWER_FIELDS)],
        input=payload,
        capture_output=True,
        text=True,
        check=True,
        cwd=root,
    )
    results = [json.loads(line) for line in completed.stdout.splitlines() if line]
    return {r["id"]: r for r in results}


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("usage: python -m lookback.engine_at <tag-or-commit|dir:path>", file=sys.stderr)
        return 2
    records = [json.loads(line) for line in sys.stdin if line.strip()]
    for result in run(args[0], records).values():
        print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
