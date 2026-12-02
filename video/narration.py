"""Writes video/narration.json: every line of the film, its voice, its scene and how it is said.

Two narrators from the owner's voice library: G (refs/girl.wav) tells the story, the lookback and the close;
B (refs/boy.wav) the machinery and the numbers. Voices never overlap: the timeline puts a gap between lines.
`caption` keeps the real spelling and figures; `spoken` is respelled for the voice only. Every figure comes from
figures.json (built by figures.py from committed files); none is typed here.
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
F = {k: v["value"] for k, v in json.loads((HERE / "figures.json").read_text("utf-8")).items()}

G = "refs/girl.wav"
B = "refs/boy.wav"
STORY = {"exaggeration": 0.55, "cfg": 0.35}
PRODUCT = {"exaggeration": 0.6, "cfg": 0.4}
CLOSE = {"exaggeration": 0.75, "cfg": 0.32}

ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def say(n: int) -> str:
    """An integer in words, the way a narrator reads it ("four thousand two hundred and three")."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        rest = n % 100
        return ONES[n // 100] + " hundred" + (" and " + say(rest) if rest else "")
    for size, name in ((1_000_000, "million"), (1000, "thousand")):
        if n >= size:
            rest = n % size
            joiner = " and " if 0 < rest < 100 else ", " if rest else ""
            return say(n // size) + " " + name + joiner + (say(rest) if rest else "")
    raise ValueError(n)


def comma(n: int) -> str:
    return f"{n:,}"


def pct(rate: float, places: int = 0) -> str:
    """0.963704 -> "96.37" with integer arithmetic on the stored digits (no float formatting drift)."""
    scaled = round(rate * 10 ** (2 + places))
    whole, frac = divmod(scaled, 10**places) if places else (scaled, 0)
    return f"{whole}.{frac:0{places}d}" if places else str(whole)


def say_pct(text: str) -> str:
    whole, _, frac = text.partition(".")
    return (
        say(int(whole))
        + (" point " + " ".join(ONES[int(d)] for d in frac) if frac else "")
        + " percent"
    )


def dollars(cents: int) -> str:
    assert cents % 100 == 0, cents
    return comma(cents // 100)


issued, correct = F["a001_issued_cents"], F["a001_correct_cents"]
assert correct - issued == 100, "the opening says one dollar a month"
assert F["a001_appellant_cents"] == F["a001_appellant_rows"] * (correct - issued)
assert F["a001_other_cents"] == F["a001_other_rows"] * 100, (
    "every other household was short one dollar a month"
)
assert F["a001_determinations"] > 500_000, "the narration says over half a million"
assert F["e3_household_recall"] == 1.0
found = F["e3_underpaid_households"]
llm_pct, eng_pct = pct(F["e6_llm_exact_rate"]), pct(F["e6_engine_exact_rate"])
e1_pct = pct(F["e1_exact_rate"], 2)
first = str(Decimal(F["e1_first_run_pct"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

# (scene, id, voice, caption, spoken or None, style)
LINES: list[tuple[str, str, str, str, str | None, dict[str, float]]] = [
    (
        "cold",
        "n01",
        G,
        f"A retiree wins a food benefit appeal. The agency had paid ${issued // 100} a month, not ${correct // 100}.",
        f"A retiree wins a food benefit appeal. The agency had paid {say(issued // 100)} dollars a month, not {say(correct // 100)}.",
        STORY,
    ),
    (
        "cold",
        "n02",
        G,
        f"The judge orders it to pay back ${F['a001_appellant_cents'] // 100}. Case closed.",
        f"The judge orders it to pay back {say(F['a001_appellant_cents'] // 100)} dollars. Case closed.",
        STORY,
    ),
    (
        "calc",
        "n03",
        B,
        "Recount works a benefit out to the cent, and every line quotes the regulation it applies.",
        None,
        PRODUCT,
    ),
    (
        "calc",
        "n04",
        B,
        "The rule says round once. The old code rounded twice, and lost a dollar.",
        None,
        PRODUCT,
    ),
    (
        "before",
        "n05",
        G,
        "Usually, that's where it ends. The same bug keeps under-paying everyone else, and almost nobody appeals.",
        None,
        STORY,
    ),
    (
        "before",
        "n06",
        G,
        f"We measured it. Fixing only the {F['e3_appellants']} people who appealed reached {F['e3_appellants']} of {comma(found)} under-paid households.",
        f"We measured it. Fixing only the {say(F['e3_appellants'])} people who appealed reached {say(F['e3_appellants'])} of {say(found)} under-paid households.",
        STORY,
    ),
    (
        "limit",
        "n07",
        B,
        f"And lost benefits can be restored for {F['restore_months']} months at most. Every month of waiting is money gone for good.",
        f"And lost benefits can be restored for {say(F['restore_months'])} months at most. Every month of waiting is money gone for good.",
        STORY,
    ),
    (
        "turn",
        "n08",
        G,
        "Recount turns a single appeal win into a fix for everyone. It is a software factory, and Qodo checks every step.",
        "Recount turns a single appeal win into a fix for everyone. It is a software factory, and Kodo checks every step.",
        PRODUCT,
    ),
    (
        "ticket",
        "n09",
        B,
        "The decision becomes a ticket, with numbered acceptance criteria.",
        None,
        PRODUCT,
    ),
    (
        "red",
        "n10",
        G,
        "The factory's agent writes the failing test first, and pushes it alone. CI turns red: a dollar short.",
        "The factory's agent writes the failing test first, and pushes it alone. C I turns red: a dollar short.",
        PRODUCT,
    ),
    (
        "review",
        "n11",
        B,
        "Then the fix. Qodo reviews it before the pull request exists, and again on the pull request.",
        "Then the fix. Kodo reviews it before the pull request exists, and again on the pull request.",
        PRODUCT,
    ),
    (
        "catch",
        "n12",
        G,
        "Qodo catches real holes. Here, one merged pull request could unlock remedies while the other half of the fix was still open. Fixed, with a test.",
        "Kodo catches real holes. Here, one merged pull request could unlock remedies while the other half of the fix was still open. Fixed, with a test.",
        PRODUCT,
    ),
    (
        "engines",
        "n13",
        B,
        f"A second engine, written separately in TypeScript, must agree to the cent. On {comma(F['two_engines_compared'])} households, it does.",
        f"A second engine, written separately in TypeScript, must agree to the cent. On {say(F['two_engines_compared'])} households, it does.",
        PRODUCT,
    ),
    (
        "guard",
        "n14",
        G,
        "The agent cannot merge. When it tried to mark the appeal merged, the state machine refused, and wrote the refusal to a hash-chained ledger.",
        None,
        PRODUCT,
    ),
    ("guard", "n15", B, "Only a person merges, and GitHub must confirm who.", None, PRODUCT),
    ("who", "n16", G, "Then the question nobody asks: who else?", None, STORY),
    (
        "who",
        "n17",
        B,
        "Recount replays over half a million past monthly payments, with the fixed engine and the second engine side by side.",
        None,
        PRODUCT,
    ),
    (
        "who",
        "n18",
        G,
        f"{comma(F['a001_other_households'])} other households were under-paid by the same bug. ${dollars(F['a001_other_cents'])}, proposed back to them, each inside its {F['restore_months']}-month window.",
        f"{say(F['a001_other_households']).capitalize()} other households were under-paid by the same bug. {say(F['a001_other_cents'] // 100).capitalize()} dollars, proposed back to them, each inside its {say(F['restore_months'])}-month window.",
        STORY,
    ),
    (
        "whosite",
        "n19",
        B,
        "This run is a preview on simulated payment history. Remedies are proposed only after a person merges the fix.",
        None,
        PRODUCT,
    ),
    (
        "safe",
        "n20",
        G,
        "And it only pays out. Nothing in Recount can lower a benefit, create a debt or close a case. Unclear cases go to a caseworker, untouched.",
        None,
        PRODUCT,
    ),
    (
        "model",
        "n21",
        B,
        f"Why not just ask a chat model? On {F['e6_units']} real cases it matched USDA {llm_pct}% of the time, and missed by up to ${F['e6_llm_max_error_cents'] // 100}.",
        f"Why not just ask a chat model? On {say(F['e6_units'])} real cases it matched U S D A {say_pct(llm_pct)} of the time, and missed by up to {say(F['e6_llm_max_error_cents'] // 100)} dollars.",
        PRODUCT,
    ),
    (
        "model",
        "n22",
        G,
        f"Recount matched {eng_pct}%, and never missed by more than ${F['e6_engine_max_error_cents'] // 100}.",
        f"Recount matched {say_pct(eng_pct)}, and never missed by more than {say(F['e6_engine_max_error_cents'] // 100)} dollars.",
        PRODUCT,
    ),
    (
        "proof",
        "n23",
        B,
        f"Against USDA's own calculations for {comma(F['e1_compared'])} households, Recount matches to the cent {e1_pct}% of the time.",
        f"Against U S D A's own calculations for {say(F['e1_compared'])} households, Recount matches to the cent {say_pct(e1_pct)} of the time.",
        PRODUCT,
    ),
    (
        "proof",
        "n24",
        G,
        f"Its first run missed the target, at {first}%. That miss is published, and it is how this bug was found.",
        f"Its first run missed the target, at {say_pct(first)}. That miss is published, and it is how this bug was found.",
        PRODUCT,
    ),
    (
        "planted",
        "n25",
        B,
        f"And on bugs we planted ourselves, the lookback found every under-paid household: {comma(found)} of {comma(found)}.",
        f"And on bugs we planted ourselves, the lookback found every under-paid household: {say(found)} of {say(found)}.",
        PRODUCT,
    ),
    (
        "hood",
        "n26",
        G,
        "Under the hood: the factory runner works one ticket at a time, with git, GitHub and Qodo behind a guard that refuses merges.",
        "Under the hood: the factory runner works one ticket at a time, with git, GitHub and Kodo behind a guard that refuses merges.",
        PRODUCT,
    ),
    (
        "hood",
        "n27",
        B,
        "Then Qodo reviews, locally and on every pull request. CI checks benefit changes and red before green.",
        "Then Kodo reviews, locally and on every pull request. C I checks benefit changes, and red before green.",
        PRODUCT,
    ),
    (
        "hood",
        "n28",
        G,
        "The lookback runs each tagged engine release on USDA's public quality-control records, and every step lands on the ledger.",
        "The lookback runs each tagged engine release on U S D A's public quality-control records, and every step lands on the ledger.",
        PRODUCT,
    ),
    (
        "hood",
        "n29",
        B,
        "The app is FastAPI and React, on AWS Lambda.",
        "The app is Fast A P I and React, on A W S Lambda.",
        PRODUCT,
    ),
    ("diff", "n30", G, "What makes it different?", None, CLOSE),
    ("diff", "n31", B, "A winning appeal becomes a failing test.", None, CLOSE),
    ("diff", "n32", G, "Two engines agree to the cent.", None, CLOSE),
    ("diff", "n33", B, "The lookback finds everyone, and only ever pays out.", None, CLOSE),
    (
        "diff",
        "n34",
        G,
        "Every step is on a ledger, checked by Qodo.",
        "Every step is on a ledger, checked by Kodo.",
        CLOSE,
    ),
    ("end", "n35", B, "Recount. One win, and everyone is found. Try it live.", None, CLOSE),
]


def main() -> None:
    out: list[dict[str, Any]] = []
    for scene, lid, voice, caption, spoken, style in LINES:
        row: dict[str, Any] = {"scene": scene, "id": lid, "ref": voice, "caption": caption, **style}
        if spoken:
            row["spoken"] = spoken
        out.append(row)
    (HERE / "narration.json").write_text(json.dumps(out, indent=1) + "\n", "utf-8")
    words = sum(len(r["caption"].split()) for r in out)
    girls = sum(r["ref"] == G for r in out)
    print(f"{len(out)} lines, {words} words, {girls} girl / {len(out) - girls} boy")


if __name__ == "__main__":
    main()
