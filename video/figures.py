"""Writes video/figures.json: every number the film shows or says, read from a committed file.

    python video/figures.py          # rebuild the registry
    python video/figures.py --check  # fail if the registry is stale against its sources

Each figure records the file it came from and the commit that file was read at. Eval results that live on
other pull-request branches are read from those branches with `git show <ref>:<path>`, pinned to the commit.
Nothing in the film is typed by hand: narration.py and make_film.py read this registry.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "figures.json"

# Where each eval result is committed (branch of its pull request), read at that branch's head.
SOURCES = {
    "e1": ("HEAD", "evals/results/e1.json"),
    # pinned: the commits these results were read at, on their pull requests' branches (fetched if absent)
    "e2": ("bb813f1f0fc45322ca64d35b68e2464329d53ea2", "evals/results/e2.json"),
    "e3": ("fd4bd1f3cf0d1d342319d05a43608bfca7dc61ec", "evals/results/e3.json"),
    "e6": ("c8f93468c2f2eaa591a0de9a26a820bb19af38c4", "evals/results/e6.json"),
    "a001": ("HEAD", "evidence/runs/A-001/lookback.json"),
    "a022": ("HEAD", "evidence/runs/A-022/lookback.json"),
    "negative": ("HEAD", "evals/NEGATIVE_RESULTS.md"),
    "restoration": ("HEAD", "lookback/restoration.json"),
    "appeal": ("HEAD", "data/appeals/A-001.md"),
    "golden": ("HEAD", "data/golden/households.yaml"),
}


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


def read(key: str) -> tuple[str, str, str]:
    """The file's text and the commit that last changed it, so an unrelated commit or merge never makes
    the registry look stale; a pinned ref reads exactly that commit."""
    ref, path = SOURCES[key]
    if ref == "HEAD":
        commit = git("log", "-1", "--format=%h", "--abbrev=12", ref, "--", path).strip()
    else:
        have = subprocess.run(
            ["git", "cat-file", "-e", f"{ref}^{{commit}}"], cwd=ROOT, capture_output=True
        )
        if have.returncode:
            # a fresh clone may lack another pull request's branch: fetch exactly the pinned commit
            git("fetch", "--quiet", "--no-tags", "origin", ref)
        commit = git("rev-parse", "--short=12", ref).strip()
    return git("show", f"{commit}:{path}"), path, commit


def headline(result: dict[str, Any], label: str) -> Any:
    for row in result["headline"]:
        if row["label"] == label:
            return row["value"]
    raise KeyError(label)


def build() -> dict[str, Any]:
    figs: dict[str, Any] = {}

    def put(name: str, value: Any, key: str, where: str) -> None:
        figs[name] = {"value": value, "source": SOURCES[key][1], "at": commits[key], "where": where}

    texts = {k: read(k) for k in SOURCES}
    commits = {k: v[2] for k, v in texts.items()}
    e1 = json.loads(texts["e1"][0])
    e2 = json.loads(texts["e2"][0])
    e3 = json.loads(texts["e3"][0])
    e6 = json.loads(texts["e6"][0])
    a001 = json.loads(texts["a001"][0])
    a022 = json.loads(texts["a022"][0])
    neg = texts["negative"][0]
    restoration = json.loads(texts["restoration"][0])

    put("e1_compared", e1["compared"], "e1", "compared")
    put("e1_exact_rate", e1["unweighted"]["exact_match_rate"], "e1", "unweighted.exact_match_rate")
    put("e1_target", e1["targets"]["exact_match_rate"], "e1", "targets.exact_match_rate")
    first = re.search(r"Exact match: ([0-9.]+)%\*\* of ([0-9,]+) compared", neg)
    assert first, "NEGATIVE_RESULTS.md no longer states the first E1 run"
    put("e1_first_run_pct", first.group(1), "negative", "E1, first run")
    shelter = re.search(
        r"Excess shelter deduction \(half of income rounded twice\) \| ([0-9,]+) \|", neg
    )
    assert shelter, "NEGATIVE_RESULTS.md no longer states the shelter rounding count"
    put("e1_shelter_bug_units", int(shelter.group(1).replace(",", "")), "negative", "shelter row")

    gold, corpus = (
        e2["results"]["golden"]["engine_reference"],
        e2["results"]["corpus"]["engine_reference"],
    )
    assert gold["disagree"] == 0 and corpus["disagree"] == 0
    put("two_engines_compared", gold["compared"] + corpus["compared"], "e2", "golden+corpus")
    put("two_engines_disagree", gold["disagree"] + corpus["disagree"], "e2", "golden+corpus")

    put(
        "e3_underpaid_households",
        headline(e3, "Under-paid households in the answer keys"),
        "e3",
        "headline",
    )
    recall = headline(e3, "Recall of under-paid households (classes run)")
    put("e3_household_recall", recall, "e3", "headline")
    put(
        "e3_status_quo_recall",
        headline(e3, "Status-quo recall of under-paid households (only the appellant fixed)"),
        "e3",
        "headline",
    )
    appellants = sum(
        1 for c in e3["classes"].values() if (c.get("status_quo") or {}).get("appellant")
    )
    put("e3_appellants", appellants, "e3", "classes.*.status_quo.appellant")
    put("e3_adverse", headline(e3, "Adverse actions"), "e3", "headline")
    put(
        "e3_classes_total",
        next(r["target"] for r in e3["headline"] if r["label"] == "Bug classes run"),
        "e3",
        "headline target",
    )
    put(
        "e3_incomplete",
        headline(e3, "Bug classes INCOMPLETE (not replayed or scored, in no total below)"),
        "e3",
        "headline",
    )

    put("e6_units", e6["llm"]["units"], "e6", "llm.units")
    put("e6_llm_exact_rate", e6["llm"]["exact_match_rate"], "e6", "llm.exact_match_rate")
    put(
        "e6_llm_max_error_cents",
        e6["llm"]["max_absolute_error_cents"],
        "e6",
        "llm.max_absolute_error_cents",
    )
    put("e6_engine_exact_rate", e6["engine"]["exact_match_rate"], "e6", "engine.exact_match_rate")
    put(
        "e6_engine_max_error_cents",
        e6["engine"]["max_absolute_error_cents"],
        "e6",
        "engine.max_absolute_error_cents",
    )

    put("a001_determinations", a001["determinations"], "a001", "determinations")
    put("a001_units", a001["units"], "a001", "units")
    put(
        "a001_other_households",
        a001["other_households"]["households_underpaid"],
        "a001",
        "other_households",
    )
    put("a001_other_rows", a001["other_households"]["remedy_rows"], "a001", "other_households")
    put(
        "a001_other_cents",
        a001["other_households"]["remedy_total_cents"],
        "a001",
        "other_households",
    )
    put("a001_appellant_cents", a001["appellant"]["remedy_total_cents"], "a001", "appellant")
    put("a001_appellant_rows", a001["appellant"]["remedy_rows"], "a001", "appellant")
    put("a001_queue_rows", a001["caseworker_queue_rows"], "a001", "caseworker_queue_rows")
    put("a001_inconclusive", a001["classes"].get("INCONCLUSIVE", 0), "a001", "classes.INCONCLUSIVE")
    put("a001_adverse", a001["adverse_actions"], "a001", "adverse_actions")
    put("a001_stage", a001["stage"], "a001", "stage")
    put("a001_ledger_entries", a001["ledger_head"]["seq"], "a001", "ledger_head.seq")
    put("a022_appellant_cents", a022["appellant"]["remedy_total_cents"], "a022", "appellant")
    put(
        "a022_other_households",
        a022["other_households"]["households_underpaid"],
        "a022",
        "other_households",
    )
    put("a022_stage", a022["stage"], "a022", "stage")

    put(
        "golden_sha256",
        hashlib.sha256(texts["golden"][0].encode()).hexdigest(),
        "golden",
        "file sha256 (rows shown in the engines scene)",
    )
    appeal = texts["appeal"][0]
    for key in ("issued_cents", "correct_cents"):
        m = re.search(rf"^{key}: (\d+)$", appeal, re.M)
        assert m, key
        put(f"a001_{key}", int(m.group(1)), "appeal", key)
    put(
        "appeal_sha256",
        hashlib.sha256(appeal.encode()).hexdigest(),
        "appeal",
        "file sha256 (finding and order shown in the opening scene)",
    )
    put("restore_months", restoration["months"]["value"], "restoration", "months.value")
    put("restore_rule", restoration["months"]["excerpt_id"], "restoration", "months.excerpt_id")
    put("restore_quote", restoration["months"]["quote"], "restoration", "months.quote")
    return figs


def main() -> int:
    figs = build()
    text = json.dumps(figs, indent=1, sort_keys=True) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text("utf-8") != text:
            print("figures.json is stale: run python video/figures.py")
            return 1
        print(f"figures.json is current ({len(figs)} figures)")
        return 0
    OUT.write_text(text, "utf-8")
    print(f"wrote {len(figs)} figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
