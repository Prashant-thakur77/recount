"""Benefit delta: how a pull request changes every corpus household's allotment.

    python -m factory.delta_report --base <commit> [--head <commit>] [--repo owner/name --pr N]
        [--out delta.json] [--markdown delta.md] [--post] [--require-qc]

The corpus is the QC FY2024 units E1 compares (mapped with `evals.e1_qc_fidelity.to_unit`), the
golden households and the seeded FY2027 corpus from `tools.corpus`. The base engine is the
`engine/` and `regs/` of the base commit, extracted to a temporary directory; the head engine is
this checkout's (or `--head`'s). Each runs in its own subprocess, so the two versions never share
a process.

AGENTS.md rule 1 (No Silent Reductions): the job fails when any household's allotment goes down
unless an issue linked from the PR body carries the label `reduces-benefit`. It also fails when
either engine cannot compute a record, because then the delta cannot be verified.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
RUNNER = Path(__file__).resolve().with_name("engine_runner.py")
GOLDEN = ROOT / "data" / "golden" / "households.yaml"
QC_CSV = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"
SEED = 20270
COUNT = 10_000
MARKER = "<!-- recount:benefit-delta -->"
REDUCES_BENEFIT = "reduces-benefit"
TOP = 10

CORPORA = ("qc_fy2024", "golden", "seeded_fy2027")
CORPUS_TITLES = {
    "qc_fy2024": "QC FY2024 (E1 units)",
    "golden": "Golden households",
    "seeded_fy2027": "Seeded FY2027",
}


# --- the corpus ---------------------------------------------------------------------------------


def qc_records(csv_path: Path) -> list[dict[str, Any]]:
    """The QC units E1 compares, as engine records. Units E1 excludes are left out."""
    from evals.e1_qc_fidelity import to_unit

    records: list[dict[str, Any]] = []
    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            unit = to_unit(row)
            if unit.excluded or unit.household is None:
                continue
            records.append(
                {
                    "id": f"qc:{row['HHLDNO'].strip()}",
                    # Defaults are left out, so a base engine without a newer optional field
                    # still reads the record.
                    "household": unit.household.model_dump(mode="json", exclude_defaults=True),
                    "options": unit.options.model_dump(mode="json", exclude_defaults=True),
                }
            )
    return records


def golden_cases(path: Path = GOLDEN) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]
    return cases


def golden_records(cases: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"id": f"golden:{c['id']}", "household": c["household"], "options": c.get("options", {})}
        for c in cases
    ]


def seeded_records(seed: int = SEED, count: int = COUNT) -> list[dict[str, Any]]:
    from tools.corpus import corpus

    return [{**r, "id": f"seeded:{r['id']}"} for r in corpus(seed, count)]


def corpus_of(record_id: str) -> str:
    prefix = record_id.split(":", 1)[0]
    return {"qc": "qc_fy2024", "golden": "golden", "seeded": "seeded_fy2027"}[prefix]


# --- running two engines ------------------------------------------------------------------------


@dataclass(frozen=True)
class Outcome:
    id: str
    status: str | None
    allotment_cents: int | None
    net_income_cents: int | None = None
    error: str | None = None


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def resolve(repo: Path, ref: str) -> str:
    return _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()


def merge_base(repo: Path, base: str, head: str) -> str:
    return _git(repo, "merge-base", base, head).decode().strip()


def extract_engine(repo: Path, commit: str, dest: Path) -> Path:
    """Write `engine/` and `regs/` as they are at `commit` into `dest`; return dest/engine."""
    paths = [p for p in ("engine", "regs") if _has_path(repo, commit, p)]
    if "engine" not in paths:
        raise FileNotFoundError(f"{commit} has no engine/ directory")
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest / "tree.tar"
    archive.write_bytes(_git(repo, "archive", "--format=tar", commit, *paths))
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    archive.unlink()
    return dest / "engine"


def _has_path(repo: Path, commit: str, path: str) -> bool:
    found = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{commit}:{path}"], capture_output=True
    )
    return found.returncode == 0


def run_engine(engine_dir: Path, records: list[dict[str, Any]]) -> dict[str, Outcome]:
    """Outcomes of one engine checkout, computed in a fresh isolated Python process."""
    payload = "".join(json.dumps(r, sort_keys=True) + "\n" for r in records)
    completed = subprocess.run(
        [sys.executable, "-I", str(RUNNER), str(engine_dir)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"engine at {engine_dir} failed: {completed.stderr.strip()[-2000:]}")
    outcomes = [Outcome(**json.loads(line)) for line in completed.stdout.splitlines() if line]
    by_id = {o.id: o for o in outcomes}
    missing = [r["id"] for r in records if r["id"] not in by_id]
    if missing:
        raise RuntimeError(f"engine at {engine_dir} returned no outcome for {missing[:5]}")
    return by_id


# --- the delta ----------------------------------------------------------------------------------


def amount(outcome: Outcome) -> int | None:
    """The monthly allotment the engine determined: 0 when ineligible, None when it could not
    determine one (INCONCLUSIVE or an error)."""
    if outcome.error or outcome.status in (None, "INCONCLUSIVE"):
        return None
    if outcome.status == "INELIGIBLE":
        return 0
    return outcome.allotment_cents or 0


@dataclass(frozen=True)
class Change:
    id: str
    corpus: str
    kind: str  # up | down | unchanged | undetermined
    base_cents: int | None
    head_cents: int | None
    change_cents: int
    base_status: str | None
    head_status: str | None


def classify(record_id: str, base: Outcome, head: Outcome) -> Change:
    """One household's change. A household that had an allotment and no longer gets a determined
    one counts as a decrease of the whole amount: the engine stopped paying it."""
    b, h = amount(base), amount(head)
    if b is not None and h is not None:
        delta = h - b
        kind = "up" if delta > 0 else "down" if delta < 0 else "unchanged"
    elif b is None and h is None:
        delta, kind = 0, "unchanged"
    elif b is not None and b > 0:
        delta, kind = -b, "down"
    else:
        delta, kind = 0, "undetermined"
    return Change(record_id, corpus_of(record_id), kind, b, h, delta, base.status, head.status)


def compare(base: Mapping[str, Outcome], head: Mapping[str, Outcome]) -> list[Change]:
    if set(base) != set(head):
        raise ValueError("base and head outcomes cover different households")
    return [classify(rid, base[rid], head[rid]) for rid in base]


def golden_check(cases: Iterable[Mapping[str, Any]], head: Mapping[str, Outcome]) -> dict[str, Any]:
    """Head engine against the hand-worked expected values in data/golden/households.yaml."""
    failed: list[str] = []
    total = 0
    for case in cases:
        total += 1
        outcome = head[f"golden:{case['id']}"]
        expected = case["expected"]
        ok = (
            outcome.error is None
            and outcome.status == expected["status"]
            and outcome.allotment_cents == expected["allotment_cents"]
            and (
                "net_income_cents" not in expected
                or outcome.net_income_cents == expected["net_income_cents"]
            )
        )
        if not ok:
            failed.append(str(case["id"]))
    return {"passed": total - len(failed), "total": total, "failed": failed}


def _tally(changes: Iterable[Change]) -> dict[str, int]:
    counts = {"units": 0, "up": 0, "down": 0, "unchanged": 0, "undetermined": 0}
    total = 0
    for change in changes:
        counts["units"] += 1
        counts[change.kind] += 1
        total += change.change_cents
    return {**counts, "total_change_cents": total}


def summarize(
    changes: list[Change],
    base: Mapping[str, Outcome],
    head: Mapping[str, Outcome],
    golden: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by_corpus = {
        name: _tally(c for c in changes if c.corpus == name)
        for name in CORPORA
        if any(c.corpus == name for c in changes)
    }
    decreases = sorted(
        (c for c in changes if c.kind == "down"), key=lambda c: (c.change_cents, c.id)
    )
    increases = sorted(
        (c for c in changes if c.kind == "up"), key=lambda c: (-c.change_cents, c.id)
    )
    errors = {
        side: sorted(o.id for o in outcomes.values() if o.error)
        for side, outcomes in (("base", base), ("head", head))
    }
    return {
        "corpora": by_corpus,
        "totals": _tally(changes),
        "largest_decreases": [asdict(c) for c in decreases[:TOP]],
        "largest_increases": [asdict(c) for c in increases[:TOP]],
        "golden": golden,
        "errors": {
            "base": len(errors["base"]),
            "head": len(errors["head"]),
            "examples": [asdict(base[i]) for i in errors["base"][:3]]
            + [asdict(head[i]) for i in errors["head"][:3]],
        },
        "changes": [asdict(c) for c in changes if c.kind != "unchanged"],
    }


def verdict(report: Mapping[str, Any], labels: Mapping[int, set[str]]) -> dict[str, Any]:
    """Pass or fail under AGENTS.md rule 1, with the reason in words."""
    down = int(report["totals"]["down"])
    errors = int(report["errors"]["base"]) + int(report["errors"]["head"])
    labelled = sorted(n for n, names in labels.items() if REDUCES_BENEFIT in names)
    linked = ", ".join(f"#{n}" for n in labels) or "none"
    if errors:
        return {
            "ok": False,
            "reduces_benefit_issues": labelled,
            "reason": f"{errors} record(s) could not be computed by an engine, so the delta "
            "cannot be verified",
        }
    if down and not labelled:
        return {
            "ok": False,
            "reduces_benefit_issues": labelled,
            "reason": f"{down:,} household(s) get less and no linked issue carries "
            f"`{REDUCES_BENEFIT}` (linked issues: {linked})",
        }
    if down:
        issues = ", ".join(f"#{n}" for n in labelled)
        return {
            "ok": True,
            "reduces_benefit_issues": labelled,
            "reason": f"{down:,} household(s) get less; {issues} carries `{REDUCES_BENEFIT}`, so a "
            "human must approve this reduction",
        }
    return {"ok": True, "reduces_benefit_issues": labelled, "reason": "no household gets less"}


# --- rendering ----------------------------------------------------------------------------------


def dollars(cents: int | None, signed: bool = False) -> str:
    if cents is None:
        return "n/a"
    sign = "-" if cents < 0 else "+" if signed and cents > 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{part:02d}"


def _row(title: str, t: Mapping[str, int]) -> str:
    return (
        f"| {title} | {t['units']:,} | {t['up']:,} | {t['down']:,} | {t['unchanged']:,} "
        f"| {t['undetermined']:,} | {dollars(t['total_change_cents'], signed=True)} |"
    )


def render_markdown(report: Mapping[str, Any]) -> str:
    v = report["verdict"]
    lines = [
        MARKER,
        f"### Benefit delta · base `{report['base'][:10]}` → head `{str(report['head'])[:10]}`",
        "",
        f"**{'PASS' if v['ok'] else 'FAIL'}**: {v['reason']}.",
        "",
        "| Corpus | Units | Up | Down | Unchanged | Undetermined | Change per month |",
        "|---|--:|--:|--:|--:|--:|--:|",
    ]
    for name, tally in report["corpora"].items():
        lines.append(_row(CORPUS_TITLES[name], tally))
    lines.append(_row("**All**", report["totals"]))
    for skipped in report.get("skipped", []):
        lines.append(f"\n_Not in this run: {skipped}._")
    if report["largest_decreases"]:
        lines += [
            "",
            "**Largest decreases**",
            "",
            "| Household | Base | Head | Change |",
            "|---|--:|--:|--:|",
        ]
        for c in report["largest_decreases"]:
            lines.append(
                f"| `{c['id']}` | {dollars(c['base_cents'])} ({c['base_status']}) "
                f"| {dollars(c['head_cents'])} ({c['head_status']}) "
                f"| {dollars(c['change_cents'], signed=True)} |"
            )
    if report["largest_increases"]:
        top = ", ".join(
            f"`{c['id']}` {dollars(c['change_cents'], signed=True)}"
            for c in report["largest_increases"][:5]
        )
        lines += ["", f"Largest increases: {top}"]
    golden = report.get("golden")
    if golden:
        failed = f" (failed: {', '.join(golden['failed'])})" if golden["failed"] else ""
        lines += [
            "",
            f"Golden (head engine vs hand-worked values): {golden['passed']}/"
            f"{golden['total']}{failed}",
        ]
    errors = report["errors"]
    lines += [
        "",
        f"Engine errors: base {errors['base']}, head {errors['head']}. "
        "Undetermined: the engine could not settle the amount on one side (INCONCLUSIVE) and "
        "nobody lost a determined allotment. A household that loses a determined allotment counts "
        "as a decrease of the whole amount.",
    ]
    return "\n".join(lines) + "\n"


# --- the job ------------------------------------------------------------------------------------


def build_records(
    qc_csv: Path | None, seed: int, count: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    cases = golden_cases()
    records = golden_records(cases) + seeded_records(seed, count)
    skipped: list[str] = []
    if qc_csv is not None and qc_csv.is_file():
        records = qc_records(qc_csv) + records
    else:
        skipped.append(f"QC FY2024 units ({qc_csv} not found; run make qc-download)")
    return records, cases, skipped


def delta(
    repo: Path,
    base_ref: str,
    head_ref: str | None,
    records: list[dict[str, Any]],
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run both engines over `records` and return the report (without a verdict)."""
    base_commit = resolve(repo, base_ref)
    with tempfile.TemporaryDirectory(prefix="recount-delta-") as tmp:
        base_dir = extract_engine(repo, base_commit, Path(tmp) / "base")
        base = run_engine(base_dir, records)
        if head_ref is None:
            head_label = _git(repo, "rev-parse", "HEAD").decode().strip() + " (working tree)"
            head = run_engine(repo / "engine", records)
        else:
            head_label = resolve(repo, head_ref)
            head = run_engine(extract_engine(repo, head_label, Path(tmp) / "head"), records)
    report = summarize(compare(base, head), base, head, golden_check(cases, head))
    return {"base": base_commit, "head": head_label, **report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="base commit (the PR's merge-base)")
    parser.add_argument("--head", help="head commit; default: this working tree")
    parser.add_argument("--qc-csv", type=Path, default=QC_CSV)
    parser.add_argument("--require-qc", action="store_true", help="fail if the QC file is missing")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--count", type=int, default=COUNT)
    parser.add_argument("--repo", help="owner/name, to read the PR's linked issues")
    parser.add_argument("--pr", type=int, help="pull request number")
    parser.add_argument("--out", type=Path, help="write the JSON report here")
    parser.add_argument("--markdown", type=Path, help="write the markdown summary here")
    parser.add_argument("--post", action="store_true", help="post or update the PR comment")
    args = parser.parse_args(argv)

    if args.require_qc and not args.qc_csv.is_file():
        print(f"{args.qc_csv} not found: run make qc-download", file=sys.stderr)
        return 2
    if args.post and not (args.repo and args.pr):
        print("--post needs --repo and --pr", file=sys.stderr)
        return 2

    from factory.github import linked_issue_labels, upsert_comment

    labels = linked_issue_labels(args.repo, args.pr) if args.repo and args.pr else {}
    records, cases, skipped = build_records(args.qc_csv, args.seed, args.count)
    report = delta(ROOT, args.base, args.head, records, cases)
    report["skipped"] = skipped
    report["linked_issues"] = {str(n): sorted(names) for n, names in labels.items()}
    report["verdict"] = verdict(report, labels)
    markdown = render_markdown(report)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown, encoding="utf-8")
    print(markdown)
    if args.post:
        print(f"PR comment {upsert_comment(args.repo, args.pr, MARKER, markdown)}")
    return 0 if report["verdict"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
