"""Writes video/film/film.json: the whole film as data.

    python video/make_film.py --meta   # structure only, for vo_timeline.py to size the scenes
    python video/make_film.py          # final, with in-scene timings read from narration/timeline.json

Nothing on screen is typed here: figures come from figures.json (figures.py), the decision text from
data/appeals/A-001.md, the ledger rows from evidence/appeals/A-022/appeal-ledger.jsonl and the A-001 lookback
ledger, the golden households from data/golden/households.yaml, and the screens from captures/ (capture.mjs).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FILM = HERE / "film" / "film.json"
META = HERE / "work" / "film_meta.json"
PUBLIC = HERE / "film" / "public"
F = {k: v["value"] for k, v in json.loads((HERE / "figures.json").read_text("utf-8")).items()}
NARR = {line["id"]: line for line in json.loads((HERE / "narration.json").read_text("utf-8"))}
TL_PATH = HERE / "narration" / "timeline.json"
TL = (
    json.loads(TL_PATH.read_text("utf-8"))
    if TL_PATH.exists() and "--meta" not in sys.argv
    else None
)
LINES = {ln["id"]: ln for ln in TL["lines"]} if TL else {}
SCENE_START = {s["id"]: s["start"] for s in TL["scenes"]} if TL else {}
SCENE_DUR = {s["id"]: s["duration"] for s in TL["scenes"]} if TL else {}

LIVE = "wtj22yx2vawpnirdv65en7apim0nxqiy.lambda-url.us-east-1.on.aws"
REPO = "github.com/Prashant-thakur77/recount"


def at(line_id: str, word: str | None = None, fallback: float = 0.5) -> float:
    """Seconds from the start of the line's scene to the line (or to `word` in it, proportionally within the take)."""
    if not TL or line_id not in LINES:
        return fallback
    ln = LINES[line_id]
    start = ln["start"] - SCENE_START[NARR[line_id]["scene"]]
    if word is None:
        return round(start, 2)
    text = NARR[line_id]["caption"]
    i = text.lower().find(word.lower())
    assert i >= 0, (line_id, word)
    return round(start + (i / max(1, len(text))) * (ln["end"] - ln["start"]), 2)


def money(cents: int) -> str:
    return f"${cents // 100:,}.{cents % 100:02d}"


# ---- sources ----
appeal_md = (ROOT / "data" / "appeals" / "A-001.md").read_text("utf-8")
# the opening shows this file's prose, so the whole file must match the one the registry read at its commit
assert hashlib.sha256(appeal_md.encode()).hexdigest() == F["appeal_sha256"], (
    "figures.json is stale against A-001.md"
)
appeal = yaml.safe_load(appeal_md.split("```yaml")[1].split("```")[0])
facts = re.findall(r"^\d\. (.+)$", appeal_md, re.M)
order = re.search(r"## Order\n\n(.+)", appeal_md)
assert order and len(facts) >= 3
issued, correct = F["a001_issued_cents"], F["a001_correct_cents"]
assert (issued, correct) == (appeal["issued_cents"], appeal["correct_cents"]), (
    "figures.json is stale against A-001.md"
)

# the decision scene's "N months x $M = $T": the monthly shortfall is the appeal's correct minus issued
monthly = correct - issued
assert F["a001_appellant_rows"] * monthly == F["a001_appellant_cents"], (
    "the appellant's restoration is not months x the monthly shortfall: the scene's sum would be wrong"
)

golden_text = (ROOT / "data" / "golden" / "households.yaml").read_text("utf-8")
assert hashlib.sha256(golden_text.encode()).hexdigest() == F["golden_sha256"], (
    "figures.json is stale against the golden file"
)
golden = yaml.safe_load(golden_text)["cases"]
golden_rows = [
    {
        "id": c["id"].split("-")[0]
        + " "
        + c["id"].split("-", 1)[1].replace("-", " ")[:15].rstrip(),
        "cents": c["expected"]["allotment_cents"],
        "status": c["expected"]["status"],
    }
    for c in golden
]

appeal_ledger = []
for raw in (
    (ROOT / "evidence" / "appeals" / "A-022" / "appeal-ledger.jsonl")
    .read_text("utf-8")
    .splitlines()
):
    e = json.loads(raw)
    appeal_ledger.append(
        {
            "seq": e["seq"],
            "actor": e["actor"],
            "action": e["action"],
            "to": e["payload"]["to"],
            "hash": e["hash"],
            "prev": e["prev_hash"],
            "why": e["payload"].get("why"),
        }
    )
assert appeal_ledger[-1]["action"] == "appeal-refused" and appeal_ledger[-1]["actor"] == "agent"

with gzip.open(
    ROOT / "evidence" / "runs" / "A-001" / "ledger.jsonl.gz", "rt", encoding="utf-8"
) as fh:
    ticks = [json.loads(next(fh)) for _ in range(24)]

# ---- captures into the film's public folder ----
(PUBLIC / "captures").mkdir(parents=True, exist_ok=True)
for clip in (HERE / "captures").glob("*.mp4"):
    for src in (clip, clip.with_suffix(".events.json")):
        if src.exists():
            dst = PUBLIC / "captures" / src.name
            if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
                shutil.copy2(src, dst)


# explicit holds and smooth-scroll times in each shot plan: a lower bound on the recording's length
PLANNED = {
    shot["id"]: sum(st.get("hold", 0) + st.get("scrollMs", 0) for st in shot["steps"]) / 1000
    for plan in ("shots_site.json", "shots_gh.json")
    for shot in json.loads((HERE / plan).read_text("utf-8"))["shots"]
}


def screen(sid: str, clip: str, url: str, trim: float = 0.0, **extra: Any) -> dict[str, Any]:
    return {
        "id": sid,
        "type": "screen",
        "src": f"captures/{clip}.mp4",
        "events": f"captures/{clip}.events.json",
        "trimBefore": trim,
        "url": url,
        "drift": False,
        "min": 4,
        **extra,
    }


QODO = "qodo"
scenes: list[dict[str, Any]] = [
    {
        "id": "cold",
        "type": "decision",
        "heading": "Fair hearing decision A-001",
        "tag": "CONSTRUCTED",
        "min": 6,
        "lines": [
            {"text": "Findings of fact", "at": 0.2, "kind": "label"},
            {
                "text": facts[2],
                "at": at("n01", "The agency", 0.8),
                "mark": money(issued).replace(".00", ""),
            },
            {"text": "Order", "at": at("n02", None, 3.0), "kind": "label"},
            {
                "text": order.group(1).split(", and restore")[0] + ".",
                "at": at("n02", None, 3.0) + 0.3,
            },
        ],
        "stampAt": at("n02", "Case closed", 5.0),
        "stamp": "APPEAL WON",
        "total": {
            "text": f"{F['a001_appellant_rows']} months \u00d7 {money(monthly).replace('.00', '')} = {money(F['a001_appellant_cents'])}",
            "at": at("n02", "pay back", 4.0),
        },
        "label": {"text": "constructed appeal · data/appeals/A-001.md"},
        "transition": {"type": "feed", "dur": 0.6},
    },
    screen(
        "calc",
        "S_calc",
        LIVE,
        trim=1.0,
        label={"text": "live site · demo household G04, the same shelter rule"},
        transition={"type": "feed", "dur": 0.6},
    ),
    {
        "id": "before",
        "type": "dots",
        "total": F["e3_underpaid_households"],
        "lit": F["e3_appellants"],
        "tone": "green",
        "mode": "status",
        "litAt": at("n06", "Fixing only", 2.0),
        "title": "Fix only the people who appeal",
        "counters": [
            {
                "label": "households repaid",
                "value": F["e3_appellants"],
                "at": at("n06", "reached", 3.0),
                "tone": "green",
            },
            {
                "label": "under-paid households",
                "value": F["e3_underpaid_households"],
                "at": at("n06", "under-paid", 4.0),
                "dur": 1.2,
            },
        ],
        "legend": "E3 · three planted bugs on simulated FY2024 history · evals/results/e3.json",
        "min": 6,
        "transition": {"type": "fade", "dur": 0.5},
    },
    {
        "id": "limit",
        "type": "quote",
        "big": f"{F['restore_months']}",
        "caption": "months, at most",
        "quote": F["restore_quote"],
        "mark": f"{F['restore_months']} months",
        "cite": f"7 CFR 273.17(b) · {F['restore_rule']} in regs/registry.yaml",
        "min": 4,
        "transition": {"type": "feed", "dur": 0.6},
    },
    {
        "id": "turn",
        "type": "kinetic",
        "lines": ["One appeal win.", "A fix for everyone."],
        "emphasis": ["everyone."],
        "kicker": "Recount",
        "sub": "a software factory · Qodo checks every step",
        "min": 4,
        "chips": [{"text": "Qodo", "at": at("n08", "Qodo", 3.0), "dur": 3.0, "tone": QODO}],
        "transition": {"type": "feed", "dur": 0.6},
    },
    screen(
        "ticket",
        "G_issue",
        "github.com/Prashant-thakur77/recount/issues/23",
        trim=0.5,
        label={"text": "GitHub · issue #23 (T-012)"},
        transition={"type": "feed", "dur": 0.6},
    ),
    screen(
        "red",
        "G_red",
        "github.com/…/actions/runs/46743079914",
        trim=1.0,
        label={"text": "CI · the failing test alone, commit 8105dff"},
        callouts=[
            {
                "at": at("n10", "red", 2.5),
                "dur": 3,
                "text": "assert -119200 == -119300",
                "x": 300,
                "y": 560,
            }
        ],
        transition={"type": "feed", "dur": 0.6},
    ),
    screen(
        "review",
        "G_pr24",
        "github.com/Prashant-thakur77/recount/pull/24",
        trim=1.0,
        label={"text": "GitHub · PR #24, the fix"},
        chips=[
            {
                "text": "Qodo · reviewing the pull request",
                "at": at("n11", "Qodo", 1.0),
                "dur": 4.5,
                "tone": QODO,
            }
        ],
        transition={"type": "feed", "dur": 0.6},
    ),
    screen(
        "catch",
        "G_pr71",
        "github.com/Prashant-thakur77/recount/pull/71",
        trim=0.8,
        label={"text": "GitHub · PR #71 (appeal A-022), Qodo review finding"},
        chips=[
            {"text": "Qodo · found it", "at": at("n12", None, 0.3), "dur": 4.0, "tone": QODO},
            {
                "text": "fixed, with a test",
                "at": at("n12", "Fixed", 6.0),
                "dur": 3.0,
                "tone": "green",
                "corner": "tl",
            },
        ],
        transition={"type": "feed", "dur": 0.6},
    ),
    {
        "id": "engines",
        "type": "engines",
        "left": {"name": "engine/", "lang": "Python"},
        "right": {"name": "reference/", "lang": "TypeScript"},
        "rows": golden_rows,
        "compared": F["two_engines_compared"],
        "disagree": F["two_engines_disagree"],
        "countAt": at("n13", "On", 3.0),
        "footnote": "golden households shown · golden + seeded corpus compared · evals/results/e2.json",
        "min": 5,
        "transition": {"type": "feed", "dur": 0.6},
    },
    {
        "id": "guard",
        "type": "ledger",
        "title": "Appeal A-022's own ledger",
        "file": "evidence/appeals/A-022/appeal-ledger.jsonl",
        "entries": appeal_ledger,
        "stampAt": at("n14", "refused", 4.0),
        "stamp": "REFUSED",
        "min": 6,
        "chips": [
            {
                "text": "only a person merges · GitHub confirms who",
                "at": at("n15", None, 7.0),
                "dur": 3.5,
                "tone": "red",
            }
        ],
        "transition": {"type": "feed", "dur": 0.6},
    },
    {
        "id": "who",
        "type": "dots",
        "total": F["a001_units"],
        "lit": F["a001_other_households"] + 1,
        "tone": "gold",
        "mode": "ripple",
        "litAt": at("n17", "replays", 1.5),
        "rippleDur": 7.0,
        "title": "Who else?",
        "counters": [
            {
                "label": "monthly payments replayed",
                "value": F["a001_determinations"],
                "at": at("n17", "replays", 1.6),
                "dur": 3.0,
                "tone": "ink",
            },
            {
                "label": "other households under-paid",
                "value": F["a001_other_households"],
                "at": at("n18", None, 6.0),
                "dur": 2.0,
                "tone": "gold",
            },
            {
                "label": "proposed back to them",
                "value": F["a001_other_cents"] // 100,
                "at": at("n18", "proposed", 8.0),
                "dur": 2.0,
                "prefix": "$",
                "tone": "gold",
            },
        ],
        "legend": "one square per household · illustration of a simulated FY2024 history on USDA QC records · preview",
        "min": 8,
        "riserInto": True,
        "transition": {"type": "fade", "dur": 0.5},
    },
    screen(
        "whosite",
        "S_who",
        LIVE + "/#/who-else",
        trim=1.2,
        label={"text": "live site · Who else · preview, the fix awaits a person's merge"},
        transition={"type": "feed", "dur": 0.6},
    ),
    screen(
        "safe",
        "S_queue",
        LIVE + "/#/caseworker",
        trim=0.8,
        label={"text": "live site · caseworker queue, no action button"},
        chips=[
            {
                "text": f"{F['a001_adverse']} adverse actions",
                "at": at("n20", "Nothing", 2.0),
                "dur": 4.0,
                "tone": "green",
            }
        ],
        transition={"type": "feed", "dur": 0.6},
    ),
    {
        "id": "model",
        "type": "proof",
        "title": "Why not just ask a chat model?",
        "metric": f"exact match with USDA, {F['e6_units']} QC cases",
        "better": "higher",
        "rows": [
            {
                "label": "Chat model alone",
                "value": F["e6_llm_exact_rate"],
                "shown": f"{round(F['e6_llm_exact_rate'] * 100)}%",
                "note": f"missed by up to {money(F['e6_llm_max_error_cents'])}",
            },
            {
                "label": "Recount",
                "value": F["e6_engine_exact_rate"],
                "ours": True,
                "shown": f"{round(F['e6_engine_exact_rate'] * 100)}%",
                "note": f"never off by more than {money(F['e6_engine_max_error_cents'])}",
            },
        ],
        "footnote": "E6 · same 200 households, same facts · evals/results/e6.json",
        "min": 6,
        "transition": {"type": "feed", "dur": 0.6},
    },
    screen(
        "proof",
        "S_rel",
        LIVE + "/#/reliability",
        trim=0.8,
        label={"text": "live site · Reliability, read from evals/results"},
        transition={"type": "feed", "dur": 0.6},
    ),
    {
        "id": "planted",
        "type": "proof",
        "title": "Planted bugs: did the lookback find everyone?",
        "metric": "under-paid households found",
        "better": "higher",
        "rows": [
            {
                "label": "Fix only the appellants",
                "value": F["e3_appellants"],
                "shown": f"{F['e3_appellants']:,}",
                "note": f"of {F['e3_underpaid_households']:,}",
            },
            {
                "label": "Recount lookback",
                "value": F["e3_underpaid_households"],
                "ours": True,
                "shown": f"{F['e3_underpaid_households']:,}",
                "note": f"of {F['e3_underpaid_households']:,} · {F['e3_adverse']} adverse actions",
            },
        ],
        "footnote": f"E3 · {F['e3_incomplete']} of {F['e3_classes_total']} bug classes INCOMPLETE (needs a cited FY2023 table) · evals/results/e3.json",
        "min": 6,
        "transition": {"type": "feed", "dur": 0.6},
    },
    {
        "id": "hood",
        "type": "pipeline",
        "title": "Under the hood",
        "token": "appeal A-001",
        "min": 14,
        "stops": [
            {"label": "Ticket", "tech": "GitHub Issues", "at": at("n26", "ticket", 1.0)},
            {
                "label": "Factory runner",
                "tech": "guarded git · gh · qodo",
                "at": at("n26", "guard", 3.0),
            },
            {
                "label": "Qodo review",
                "tech": "local + every PR",
                "at": at("n27", "Qodo", 5.0),
                "hero": True,
            },
            {
                "label": "CI gates",
                "tech": "benefit-delta · repro-first",
                "at": at("n27", "CI", 7.0),
            },
            {
                "label": "Person merges",
                "tech": "GitHub confirms who",
                "at": at("n27", "red before green", 8.5),
                "guard": True,
            },
            {"label": "Lookback", "tech": "tagged releases · USDA QC", "at": at("n28", None, 10.0)},
            {"label": "Ledger", "tech": "sha-256 hash chain", "at": at("n28", "ledger", 12.0)},
            {
                "label": "The app",
                "tech": "FastAPI · React · AWS Lambda",
                "at": at("n29", None, 13.0),
            },
        ],
        "transition": {"type": "feed", "dur": 0.6},
    },
    {
        "id": "diff",
        "type": "checklist",
        "title": "What makes it different",
        "min": 8,
        "items": [
            {
                "text": "A winning appeal becomes a failing test.",
                "evidence": "commit 8105dff · CI red before the fix",
                "at": at("n31", None, 1.5),
            },
            {
                "text": "Two engines agree to the cent.",
                "evidence": f"{F['two_engines_compared']:,} households · {F['two_engines_disagree']} disagree · e2.json",
                "at": at("n32", None, 3.0),
            },
            {
                "text": "It finds everyone, and only pays out.",
                "evidence": f"{F['e3_underpaid_households']:,} of {F['e3_underpaid_households']:,} · {F['e3_adverse']} adverse · e3.json",
                "at": at("n33", None, 4.5),
            },
            {
                "text": "Every step on a ledger, checked by Qodo.",
                "evidence": f"{F['a001_ledger_entries']:,} hash-chained entries · Qodo on every PR",
                "at": at("n34", None, 6.0),
            },
        ],
        "transition": {"type": "feed", "dur": 0.6},
    },
    {
        "id": "end",
        "type": "endcard",
        "name": "Recount",
        "tagline": "One win, and everyone is found.",
        "live": f"https://{LIVE}",
        "links": [REPO, "Qodo Hackathon 2026"],
        "backdrop": False,
        "min": 6,
    },
]

for i, s in enumerate(scenes):
    if s["type"] not in ("endcard",):
        s["ledger"] = {"seq": ticks[i]["seq"], "hash": ticks[i]["hash"]}
    if TL and s["id"] in SCENE_DUR:
        s["duration"] = SCENE_DUR[s["id"]]
    elif "duration" not in s:
        s["duration"] = s.get("min", 4)

# A screen scene must never outlast its recording (the last frames would be empty): fail the build instead.
if TL:
    for s in scenes:
        if s["type"] != "screen":
            continue
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(PUBLIC / s["src"]),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        need = s["duration"] + s.get("trimBefore", 0) + (s.get("transition") or {}).get("dur", 0)
        # the shot plan must also hold long enough, so a fresh capture never comes back short
        shot = Path(s["src"]).stem
        held = PLANNED.get(shot, 0.0)
        assert held >= need, (
            f"shot {shot} plans {held:.1f} s of holds, scene {s['id']} needs {need:.1f} s: lengthen its last hold"
        )
        assert float(probe.stdout) >= need, (
            f"{s['src']} is {float(probe.stdout):.1f} s, scene {s['id']} needs {need:.1f} s: re-capture with a longer hold"
        )

missing = [
    sid for sid in {line["scene"] for line in NARR.values()} if sid not in {s["id"] for s in scenes}
]
assert not missing, f"narration scenes with no picture: {missing}"

film = {
    "title": "Recount",
    "fps": 30,
    "width": 1920,
    "height": 1080,
    "theme": {
        "bg": "#14181f",
        "surface": "#ffffff",
        "fg": "#f7f5ef",
        "muted": "#c9c4b8",
        "accent": "#e0a526",
        "accent2": "#f6dc9c",
        "good": "#1f9a72",
        "bad": "#d23b3b",
    },
    "scenes": scenes,
}
out = META if "--meta" in sys.argv else FILM
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(film, indent=1) + "\n", "utf-8")
total = sum(s["duration"] for s in scenes)
print(f"wrote {out.relative_to(HERE)}: {len(scenes)} scenes, {total:.1f} s")
