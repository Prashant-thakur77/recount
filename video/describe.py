"""Writes video/out/DESCRIPTION.md: the upload title, description and chapters, from the film data.

Chapters come from the scene starts in film/film.json; every figure comes from figures.json.

    python3 video/describe.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
F = {k: v["value"] for k, v in json.loads((HERE / "figures.json").read_text("utf-8")).items()}
film = json.loads((HERE / "film" / "film.json").read_text("utf-8"))

CHAPTERS = {
    "cold": "One appeal, seven dollars",
    "before": "Why one fix is not enough",
    "turn": "Recount",
    "ticket": "Ticket, failing test, Qodo review",
    "engines": "Two engines, one answer",
    "guard": "Only a person merges",
    "who": "Who else?",
    "safe": "It only pays out",
    "model": "Why not just ask a chat model?",
    "proof": "Proof against USDA",
    "hood": "Under the hood",
    "diff": "What makes it different",
}

t = 0.0
chapters = []
for s in film["scenes"]:
    if s["id"] in CHAPTERS:
        m, sec = divmod(int(t), 60)
        chapters.append(f"{m}:{sec:02d} {CHAPTERS[s['id']]}")
    t += s["duration"]

live = next(s for s in film["scenes"] if s["type"] == "endcard")["live"]
text = (
    f"""# Recount: one appeal win, a fix for everyone

When one family wins a SNAP benefits appeal, Recount turns the win into a failing test, ships a fix through Qodo
review and a human-guarded merge, then replays past payments to find every other household the same bug under-paid.
It never lowers a benefit, creates a debt or closes a case.

Live site: {live}
Code and evidence: https://github.com/Prashant-thakur77/recount

What the film shows (every figure from a committed result file):
- Against USDA's own calculated benefits for {F["e1_compared"]:,} QC FY2024 households, the engine matches to the cent {F["e1_exact_rate"] * 100:.2f}% of the time (evals/results/e1.json). The first run missed its target; that miss is published.
- Appeal A-001 (constructed): the lookback replayed {F["a001_determinations"]:,} monthly payments on a simulated FY2024 history and found {F["a001_other_households"]:,} other households under-paid, ${F["a001_other_cents"] // 100:,} to propose back. It is a preview until a person merges the fix.
- On planted bugs, the lookback found {F["e3_underpaid_households"]:,} of {F["e3_underpaid_households"]:,} under-paid households; fixing only the appellants found {F["e3_appellants"]} (evals/results/e3.json). One bug class is INCOMPLETE.
- A chat model alone matched USDA {round(F["e6_llm_exact_rate"] * 100)}% of the time on {F["e6_units"]} cases; the engine {round(F["e6_engine_exact_rate"] * 100)}% (evals/results/e6.json).

Chapters
"""
    + "\n".join(chapters)
    + """

Recount is not an eligibility determination system and not legal advice. All appeals shown are constructed; the QC
records are de-identified public-use data.
"""
)
out = HERE / "out" / "DESCRIPTION.md"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(text, "utf-8")
print(f"wrote {out}")
