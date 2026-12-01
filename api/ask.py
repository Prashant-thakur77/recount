"""Ask Recount: a plain-language question answered only from the calculator's cited lines.

An LLM explains a household's allotment by calling Recount's calculator as a tool. It never does
the arithmetic: the tool runs the engine here, through the same code path as POST /api/calc, and
the model only explains the lines it gets back.

After the model answers, the answer is checked in code before anyone sees it:

- the calculator must have run successfully in this conversation;
- every line id (SNAP.*, ROUND.*) and registry excerpt id (REG-*) in the answer must appear in
  this conversation's tool results, and each [line | excerpt] citation must be a real pair;
- every dollar amount in the answer must equal an amount in those tool results, and every
  paragraph that states an amount must carry a citation;
- the answer must not state eligibility as a determination or suggest lowering a benefit.

Anything else is replaced by a decline that says why. Nothing is stored.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, ValidationError
from recount_engine import Household, Line, Options, Result, calculate

MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
TOOL_NAME = "recount_calculate"
MAX_TOOL_CALLS = 3
MAX_ROUNDS = 4
MAX_TOKENS_PER_CALL = 8000
MAX_OUTPUT_TOKENS = 20000  # across the whole conversation
MAX_QUESTION_CHARS = 1000
# The deployed Lambda stops a request at 30 seconds; finish (or decline) well before that.
DEADLINE_SECONDS = 25
MIN_CALL_SECONDS = 3
EFFORT = (
    "low"  # a short explanation of lines already worked out; keeps the turn inside the deadline
)

NOTICE = (
    "Not an eligibility determination and not legal advice. Every amount comes from the "
    "calculator's cited lines; a person decides the case."
)

Reason = Literal["no_tool_call", "tool_failed", "unverified", "incomplete", "unavailable"]

DECLINES: dict[Reason, str] = {
    "no_tool_call": (
        "I can't answer without running the calculator, and it was not run for this question."
    ),
    "tool_failed": "I can't answer without running the calculator: it could not run ({detail}).",
    "unverified": (
        "The explanation could not be verified against the calculator's cited lines "
        "({detail}), so it is not shown."
    ),
    "incomplete": "I can't answer this from the calculator's cited lines ({detail}).",
    "unavailable": "I can't answer right now: the language model could not be reached.",
}

SYSTEM = f"""You explain SNAP allotments worked out by Recount's calculator. You are not the \
calculator and you never do its work.

Rules:
1. Call the {TOOL_NAME} tool before you answer, and answer only from what it returns. If it was \
not run or it returned an error, say that you can't answer without running the calculator.
2. Never do arithmetic. Do not add, subtract, multiply, divide, estimate or round any amount. \
State a dollar amount only exactly as the tool output shows it, with dollars and cents (for \
example $706.00). Never state a difference or total that the tool output does not show.
3. Cite every statement that rests on the calculation with the line id and the excerpt id from \
the tool output, in exactly this form: [SNAP.SHELTER_DED | REG-273.9-d-6-ii]. Every paragraph \
that states an amount needs at least one citation. Use only ids that appear in the tool output.
4. Do not say whether anyone is or is not eligible: the calculator's status is a calculation, \
not a determination. Do not give legal advice. Never suggest lowering a benefit. If the question \
asks what could change the amount, say that an advocate or caseworker should review the facts.
5. Answer in plain language, in a few short paragraphs and no more than 200 words. No headings."""

LINE_ID = re.compile(r"\b(?:SNAP|ROUND)\.[A-Z0-9_]+\b")
EXCERPT_ID = re.compile(r"\bREG-[A-Za-z0-9.\-]*[A-Za-z0-9]")
CITATION = re.compile(
    r"\[\s*((?:SNAP|ROUND)\.[A-Z0-9_]+)\s*\|\s*(REG-[A-Za-z0-9.\-]*[A-Za-z0-9])\s*\]"
)
AMOUNT = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?!\d|,\d)")
NOTE_NUMBER = re.compile(r"\b\d+\b(?!%)")
DETERMINATION = re.compile(
    r"\b(?:you|they|he|she|the household|this household|your household|the family)\s+"
    r"(?:are|is|was|were|will be|would be)\s+(?:not\s+)?(?:eligible|ineligible)\b"
    r"|\b(?:you|they|the household|this household|your household|the family)\s+"
    r"(?:do(?:es)?\s+not\s+|don't\s+|doesn't\s+)?qualif(?:y|ies)\b",
    re.IGNORECASE,
)
LOWERING = re.compile(
    r"\b(?:should|recommend\w*|suggest\w*|advis\w*)\b[^.\n]{0,80}"
    r"\b(?:lower\w*|reduc\w*|decreas\w*|cut\w*)\b[^.\n]{0,40}\b(?:benefit|allotment)s?\b",
    re.IGNORECASE,
)


class Citation(BaseModel):
    line_id: str
    excerpt_id: str
    label: str
    amount_cents: int
    rule: str
    excerpt: str


class AskResponse(BaseModel):
    status: Literal["answered", "declined"]
    answer: str
    reason: Reason | None = None
    citations: list[Citation] = []
    tool_calls: int = 0
    notice: str = NOTICE


Calculate = Callable[[Household, Options], Result]


@dataclass
class _Seen:
    """Everything the calculator returned in this conversation."""

    lines: dict[tuple[str, str], Line] = field(default_factory=dict)
    ids: set[str] = field(default_factory=set)
    excerpts: set[str] = field(default_factory=set)
    amounts: set[int] = field(default_factory=set)

    def add(self, payload_text: str, result: Result, amounts: set[int]) -> None:
        for line in result.lines:
            self.lines.setdefault((line.id, line.excerpt_id), line)
        self.ids.update(LINE_ID.findall(payload_text))
        self.excerpts.update(EXCERPT_ID.findall(payload_text))
        self.amounts.update(amounts)


def dollars(cents: int) -> str:
    """Integer cents as dollars: 70600 -> "$706.00", -70600 -> "-$706.00"."""
    whole, rest = divmod(abs(cents), 100)
    sign = "-" if cents < 0 else ""
    return f"{sign}${whole:,}.{rest:02d}"


def _readable_note(note: str, amounts: set[int]) -> str:
    """The engine writes some notes in cents; give the model dollars, as the UI does."""
    if not re.search(r"\bcents\b", note):
        return note

    def swap(match: re.Match[str]) -> str:
        value = int(match.group(0))
        amounts.add(value)
        return dollars(value)

    return NOTE_NUMBER.sub(swap, note).replace(" cents", "")


def tool_payload(household: Household, result: Result) -> tuple[dict[str, Any], set[int]]:
    """What the model sees from one calculation, and every amount in it (in cents)."""
    amounts: set[int] = set()
    facts: dict[str, Any] = {}
    for name, value in household.model_dump().items():
        if name.endswith("_cents") and isinstance(value, int):
            amounts.add(value)
            facts[name.removesuffix("_cents")] = dollars(value)
        else:
            facts[name] = value
    lines = []
    for line in result.lines:
        amounts.add(abs(line.amount_cents))
        lines.append(
            {
                "id": line.id,
                "label": line.label,
                "kind": line.kind,
                "amount": dollars(line.amount_cents),
                "rule": line.rule,
                "excerpt_id": line.excerpt_id,
                "excerpt": line.excerpt,
                "rounding": line.rounding,
                "note": _readable_note(line.note, amounts) if line.note else None,
            }
        )
    allotment = None
    if result.allotment_cents is not None:
        amounts.add(result.allotment_cents)
        allotment = dollars(result.allotment_cents)
    payload = {
        "status": result.status.value,
        "allotment_per_month": allotment,
        "fiscal_year": result.fiscal_year,
        "unit_size": result.unit_size,
        "area": result.area,
        "ineligible_reasons": result.ineligible_reasons,
        "inconclusive_reasons": result.inconclusive_reasons,
        "lines": lines,
        "household": facts,
    }
    return payload, amounts


def tool_definition(household_attached: bool) -> dict[str, Any]:
    description = (
        "Runs Recount's SNAP calculator and returns the monthly allotment with every line of the "
        "calculation. Each line has an id, a dollar amount, the regulation it rests on and a "
        "registry excerpt id with the excerpt's text. This is the only source of amounts."
    )
    if household_attached:
        return {
            "name": TOOL_NAME,
            "description": description
            + " The household is attached to the question, so the tool takes no input.",
            "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        }
    return {
        "name": TOOL_NAME,
        "description": description
        + " Pass the household's facts exactly as the question states them; money is integer "
        "cents per month.",
        "input_schema": {
            "type": "object",
            "properties": {
                "household": Household.model_json_schema(),
                "options": Options.model_json_schema(),
            },
            "required": ["household"],
            "additionalProperties": False,
        },
    }


def _user_prompt(question: str, household_attached: bool) -> str:
    if household_attached:
        where = f"The household is attached. Call {TOOL_NAME} to run the calculator on it."
    else:
        where = (
            f"No household is attached. If the question states the household's facts, call "
            f"{TOOL_NAME} with them. If it does not, say which facts are needed."
        )
    return f"{where}\n\n<question>\n{question}\n</question>"


def _decline(reason: Reason, detail: str = "", tool_calls: int = 0) -> AskResponse:
    return AskResponse(
        status="declined",
        answer=DECLINES[reason].format(detail=detail),
        reason=reason,
        tool_calls=tool_calls,
    )


def verify(text: str, seen: _Seen, tool_calls: int) -> AskResponse:
    """Return the answer only if every id and amount in it comes from the tool results."""

    def unverified(detail: str) -> AskResponse:
        return _decline("unverified", detail, tool_calls)

    if not seen.lines:
        return _decline("no_tool_call", tool_calls=tool_calls)
    if not text.strip():
        return unverified("the answer was empty")
    pairs = CITATION.findall(text)
    if not pairs:
        return unverified("it cites no line")
    for line_id, excerpt_id in pairs:
        if (line_id, excerpt_id) not in seen.lines:
            return unverified(f"{line_id} | {excerpt_id} is not a line the calculator returned")
    for line_id in LINE_ID.findall(text):
        if line_id not in seen.ids:
            return unverified(f"{line_id} is not in the calculator's output")
    for excerpt_id in EXCERPT_ID.findall(text):
        if excerpt_id not in seen.excerpts:
            return unverified(f"{excerpt_id} is not in the calculator's output")
    for match in AMOUNT.finditer(text):
        whole = int(match.group(1).replace(",", ""))
        cents = whole * 100 + int((match.group(2) or "").ljust(2, "0"))
        if cents not in seen.amounts:
            return unverified(f"{match.group(0)} is not an amount in the calculator's output")
    for paragraph in text.splitlines():
        if AMOUNT.search(paragraph) and not CITATION.search(paragraph):
            return unverified("a statement of an amount has no citation")
    if DETERMINATION.search(text):
        return unverified("it states eligibility as a determination")
    if LOWERING.search(text):
        return unverified("it suggests lowering a benefit")
    citations: list[Citation] = []
    for line_id, excerpt_id in dict.fromkeys(pairs):
        line = seen.lines[(line_id, excerpt_id)]
        citations.append(
            Citation(
                line_id=line.id,
                excerpt_id=line.excerpt_id,
                label=line.label,
                amount_cents=line.amount_cents,
                rule=line.rule,
                excerpt=line.excerpt,
            )
        )
    return AskResponse(
        status="answered", answer=text.strip(), citations=citations, tool_calls=tool_calls
    )


def _input_household(
    tool_input: Any, household: Household | None, options: Options
) -> tuple[Household, Options]:
    """The household the calculator runs on. An attached household always wins."""
    if household is not None:
        return household, options
    if not isinstance(tool_input, dict):
        raise ValueError("the tool input is not an object")
    return (
        Household.model_validate(tool_input.get("household")),
        Options.model_validate(tool_input.get("options") or {}),
    )


def ask(
    question: str,
    household: Household | None,
    options: Options,
    client: Any,
    *,
    calculator: Calculate = calculate,
    model: str = MODEL,
    transcript: list[dict[str, Any]] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> AskResponse:
    """Answer `question` by letting the model call the calculator, then check the answer.

    `client` is an Anthropic client (or a test double with the same `beta.messages.create`).
    `transcript`, when given, receives each model turn and tool result for the evidence record.
    """
    log = transcript if transcript is not None else []
    tool = tool_definition(household is not None)
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": _user_prompt(question, household is not None)}
    ]
    log.append({"role": "user", "content": messages[0]["content"]})
    seen = _Seen()
    calls = 0
    output_tokens = 0
    deadline = clock() + DEADLINE_SECONDS
    for _ in range(MAX_ROUNDS):
        remaining = deadline - clock()
        if remaining < MIN_CALL_SECONDS:
            return _decline("incomplete", "it ran out of time", calls)
        try:
            response = client.beta.messages.create(
                model=model,
                max_tokens=MAX_TOKENS_PER_CALL,
                system=SYSTEM,
                tools=[tool],
                messages=messages,
                output_config={"effort": EFFORT},
                betas=[FALLBACK_BETA],
                fallbacks="default",
                timeout=remaining,
            )
        except anthropic.APIError:
            return _decline("unavailable", tool_calls=calls)
        usage = getattr(response, "usage", None)
        output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
        content = list(response.content)
        texts = [block.text for block in content if block.type == "text"]
        uses = [block for block in content if block.type == "tool_use"]
        log.append(
            {
                "role": "assistant",
                "stop_reason": response.stop_reason,
                "text": "".join(texts),
                "tool_calls": [{"name": u.name, "input": u.input} for u in uses],
            }
        )
        if response.stop_reason == "refusal":
            return _decline("incomplete", "the model declined", calls)
        if response.stop_reason == "max_tokens" or output_tokens > MAX_OUTPUT_TOKENS:
            return _decline("incomplete", "the answer was too long", calls)
        if not uses:
            return verify("".join(texts), seen, calls)

        messages.append({"role": "assistant", "content": content})
        results: list[dict[str, Any]] = []
        for use in uses:
            calls += 1
            if calls > MAX_TOOL_CALLS:
                return _decline("incomplete", "too many calculator calls", calls)
            if use.name != TOOL_NAME:
                results.append(_error(use.id, f"unknown tool {use.name!r}"))
                continue
            try:
                used, used_options = _input_household(use.input, household, options)
            except (ValidationError, ValueError) as exc:
                # The model mistyped the facts it was given; it may correct them and call again.
                results.append(_error(use.id, f"invalid household: {exc}"))
                continue
            try:
                result = calculator(used, used_options)
                payload, amounts = tool_payload(used, result)
            except Exception as exc:  # the calculator itself failed: decline, never guess
                return _decline("tool_failed", type(exc).__name__, calls)
            text = json.dumps(payload, ensure_ascii=False)
            seen.add(text, result, amounts)
            results.append({"type": "tool_result", "tool_use_id": use.id, "content": text})
        log.append({"role": "tool", "results": results})
        messages.append({"role": "user", "content": results})
    return _decline("incomplete", "the model did not finish", calls)


def _error(tool_use_id: str, message: str) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": message, "is_error": True}
