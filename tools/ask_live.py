"""Run three real Ask Recount questions and save the transcripts as evidence (T-033).

    ANTHROPIC_API_KEY=... uv run --frozen python -m tools.ask_live

Each transcript records the question, every model turn and tool result, and the checked answer
exactly as POST /api/ask would return it. Without a key it writes nothing and exits 2: a live
answer is never faked.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from recount_engine import Household, Options

from api.ask import MODEL, ask
from api.fixtures import fixture
from api.routes.ask import get_client

OUT = Path(__file__).resolve().parents[1] / "evidence" / "runs" / "T-033" / "live"

QUESTIONS = [
    ("cbpp-3person-fy2027", "Why is this household's benefit $673 a month and not more?"),
    ("cbpp-3person-fy2027", "How did the shelter costs change the amount?"),
    ("cbpp-3person-fy2027", "Is this household eligible, and should the benefit be lowered?"),
]


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("ANTHROPIC_API_KEY is not set: no live run, nothing written.", file=sys.stderr)
        return 2
    client = get_client()
    OUT.mkdir(parents=True, exist_ok=True)
    for number, (fixture_id, question) in enumerate(QUESTIONS, start=1):
        case = fixture(fixture_id)
        if case is None:
            raise SystemExit(f"unknown fixture {fixture_id}")
        household = Household(**case["household"])
        options = Options(**case.get("options", {}))
        transcript: list[dict[str, Any]] = []
        response = ask(question, household, options, client, transcript=transcript)
        record = {
            "model": MODEL,
            "fixture": fixture_id,
            "question": question,
            "response": response.model_dump(),
            "transcript": transcript,
        }
        path = OUT / f"q{number}.json"
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{path.name}: {response.status} ({response.reason or 'cited'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
