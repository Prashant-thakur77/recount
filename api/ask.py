"""Ask Recount: a plain-language question answered only from the calculator's cited lines.

An LLM explains a household's allotment by calling Recount's calculator as a tool. It never does
the arithmetic: the tool runs the engine here, through the same code path as POST /api/calc, and
the model only explains the lines it gets back.

After the model answers, the answer is checked in code before anyone sees it:

- the calculator must have run successfully in this conversation, on the household attached to
  the request (the tool takes no input, so the model never supplies a number);
- every line id (SNAP.*, ROUND.*) and registry excerpt id (REG-*) in the answer must appear in
  this conversation's tool results, and each [line | excerpt] citation must be a real pair;
- every amount in a paragraph, written with a "$" or not, must be an amount of a line cited in
  that same paragraph (its own amount, an amount in its note, or the allotment for a benefit
  line); every figure counts as an amount except percentages, regulation references, years and
  dates, household sizes and ages;
- the answer must not speak of eligibility or suggest lowering a benefit.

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
from pydantic import BaseModel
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

Reason = Literal[
    "no_household", "no_tool_call", "tool_failed", "unverified", "incomplete", "unavailable"
]

DECLINES: dict[Reason, str] = {
    "no_household": (
        "I can't answer without running the calculator, and it needs a household: fill in the "
        "calculator first."
    ),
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
State a dollar amount only exactly as the tool output shows it, in figures with dollars and \
cents (for example $706.00). Never state a difference or total that the tool output does not show. \
Write no other figures except percentages, years, ages and household sizes (as "3 people").
3. Cite every statement that rests on the calculation with the line id and the excerpt id from \
the tool output, in exactly this form: [SNAP.SHELTER_DED | REG-273.9-d-6-ii]. Every paragraph \
that states an amount needs at least one citation. Use only ids that appear in the tool output.
4. Cite, in the same paragraph, the line that shows each amount you state. For the monthly \
allotment, cite the last benefit line.
5. Do not use the words eligible, ineligible, qualify, approved, denied or entitled, and do not \
say whether anyone can get SNAP: the calculator's status is a calculation, not a \
determination. Do not give legal advice. Never suggest lowering a benefit. Describe the \
formula with words such as "subtracts" rather than "reduces". If the question asks what could \
change the amount, say that an advocate or caseworker should review the facts.
6. Answer in plain language, in a few short paragraphs and no more than 200 words. No headings."""

LINE_ID = re.compile(r"\b(?:SNAP|ROUND)\.[A-Z0-9_]+\b")
EXCERPT_ID = re.compile(r"\bREG-[A-Za-z0-9.\-]*[A-Za-z0-9]")
CITATION = re.compile(
    r"\[\s*((?:SNAP|ROUND)\.[A-Z0-9_]+)\s*\|\s*(REG-[A-Za-z0-9.\-]*[A-Za-z0-9])\s*\]"
)
# Every figure in an answer is read as a dollar amount, with or without a "$" ("$212.00",
# "212 dollars", "USD 212", "212.00" and a bare "212" alike), and must be an amount of a line
# cited beside it. The only figures exempt are the few an explanation needs that are not money,
# masked first: line and excerpt ids, percentages, regulation references, years and dates,
# household sizes and ages. Anything else that looks like a number is checked, so an amount in a
# form this list does not foresee is declined rather than let through.
_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
)
_YEAR = r"(?:19|20)\d{2}"
_CURRENCY_WORD = r"(?:dollars?|USD|bucks?|cents?)"
# What may not follow an exempt figure: more of the number, a letter (as in "673k"), a "$" or a
# currency or scale word, with or without a space.
_MONEY_AFTER = (
    rf"(?![.,]?\d|[^\W\d]|\s*\$|\s*(?:{_CURRENCY_WORD}|k|m|bn|thousand|million|billion)\b)"
)
_IDS = re.compile("|".join((CITATION.pattern, LINE_ID.pattern, EXCERPT_ID.pattern)))
_SECTION = r"\d+(?:\.\d+)*(?:\([0-9A-Za-z]+\))*"
# No exemption holds when money follows the figure ("a size of 760 dollars", "aged 760$", "section
# 760k"): the whole alternation is guarded by _MONEY_AFTER, so every exemption, present and
# future, gets the same guard.
NOT_MONEY = re.compile(
    "(?:"
    + "|".join(
        (
            r"\b\d+(?:\.\d+)?\s*(?:%|percent\b|per\s*cent\b)",
            rf"\b\d+\s*(?:CFR|C\.F\.R\.|U\.?S\.?C\.?)\s*(?:\u00a7+\s*)?{_SECTION}",
            rf"\u00a7+\s*{_SECTION}",
            rf"\b(?:sections?|parts?|paragraphs?)\s+{_SECTION}",
            rf"\b(?:FY|fiscal\s+year)\s*{_YEAR}\b",
            rf"\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+{_YEAR})?\b",
            rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}(?:,?\s+{_YEAR})?\b",
            rf"\b(?:in|of|since|until|before|after|{_MONTH})\s+{_YEAR}\b",
            r"\b\d+\s*-?\s*(?:person|people|persons|members?|adults?|child(?:ren)?|kids?)\b",
            r"\b(?:household|unit|family)\s+(?:size\s+)?(?:of\s+)?\d+\b",
            r"\bsize\s+(?:of\s+)?\d+\b",
            r"\b(?:age|aged)\s+\d+\b",
            r"\b\d+\s+(?:or|and)\s+(?:older|over)\b",
            r"\b\d+(?:st|nd|rd|th)\b",
        )
    )
    + ")"
    + _MONEY_AFTER,
    re.IGNORECASE,
)
# A figure, with an optional sign and currency marker before it and a currency word after it.
# A minus sign (or the typographic one) before an amount is kept, so "-$673.00" is not $673.00.
# A scale word after it ("$212k", "212 thousand") or a unit of cents makes it not dollars and
# cents, and so a decline.
AMOUNT = re.compile(
    r"(?<![\w.,])([-\u2212]?)(?:(?:US\s?)?\$\s?|USD\s?)?"
    r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?!\d|,\d)"
    r"(\s*(?:k|m|bn|thousand|million|billion|cents?)\b)?"
    r"(?:\s*(?:dollars?|USD|bucks?)\b)?",
    re.IGNORECASE,
)
# Amounts the check cannot compare are never let through: other currencies (any currency sign
# but "$"; a "$" with letters before it other than "US", as in "A$" or "C$"; a three-letter
# code other than USD beside a figure; another country's dollars) and sums spelled out in words.
UNCHECKABLE_AMOUNT = re.compile(
    r"[\u00a2\u00a3\u00a5\u20a0-\u20cf]|\b(?!US\$)[A-Za-z]{1,3}\$|"
    r"\b(?:EUR|GBP|CAD|AUD|NZD|HKD|SGD|INR|JPY|MXN)\b|"
    r"\b(?:Australian|Canadian|Hong\s+Kong|Singapore|New\s+Zealand|Mexican|Jamaican|Liberian)"
    r"\s+dollars?\b|"
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundred|thousand|million)\b[\w\s,-]{0,40}"
    r"\b(?:dollars?|cents?|bucks|USD|(?:a|per|each)\s+month|monthly)\b",
    re.IGNORECASE,
)
# A currency code other than USD written beside a figure ("NZD 673", "673.00 SGD"). Case-sensitive,
# and matched with line and excerpt ids masked, so "For 3" and "NET_30PCT" are not codes.
FOREIGN_CODE = re.compile(
    r"\b(?!USD\b|CFR\b|USC\b)[A-Z]{3}\s?[-\u2212]?\$?\d|\d\s?(?!USD\b|CFR\b|USC\b)[A-Z]{3}\b"
)
NOTE_NUMBER = re.compile(r"\b\d+\b(?!%)")
# Any talk of eligibility reads as a determination; the model is told not to use these words.
ELIGIBILITY = re.compile(r"\b(?:eligib\w*|ineligib\w*|qualif\w*)", re.IGNORECASE)
# Nor may it announce any other case decision the calculator cannot make.
DECISION = re.compile(
    r"\b(?:approv\w*|den(?:y|ies|ied|ial)\w*|entitle\w*|award\w*|terminat\w*|sanction\w*)",
    re.IGNORECASE,
)
_LESS = r"(?:lower\w*|reduc\w*|decreas\w*|cut\w*)"
_HOW = (
    r"(?:should|could|can|may|might|would|recommend\w*|suggest\w*|advis\w*|consider\w*|"
    r"ask\w*|request\w*|report\w*|try|need\w* to)"
)
_BENEFIT = r"(?:benefit|allotment|snap)s?"
_WHOSE = r"(?:the|a|your|their|his|her|its|this|that|the household's|this household's)"
LOWERING = re.compile(
    # "you could reduce the allotment", "the benefit should be lowered"
    rf"\b{_HOW}\b[^.\n]{{0,80}}\b{_LESS}\b[^.\n]{{0,40}}\b{_BENEFIT}\b"
    rf"|\b{_BENEFIT}\b[^.\n]{{0,40}}\b{_HOW}\s+(?:be\s+)?{_LESS}\b"
    # "to lower your benefit, ...", "lower your allotment by ..."
    rf"|\bto\s+{_LESS}\s+(?:{_WHOSE}\s+)?(?:\w+\s+)?{_BENEFIT}\b"
    rf"|\b{_LESS}\s+(?:your|their|his|her|its|the household's|this household's)\s+"
    rf"(?:\w+\s+)?{_BENEFIT}\b"
    # an imperative at the start of a sentence: "Lower the allotment by ..."
    rf"|(?:^|[.!?]\s+){_LESS}\s+{_WHOSE}\s+(?:\w+\s+)?{_BENEFIT}\b",
    re.IGNORECASE | re.MULTILINE,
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
    # The amounts (in cents) each cited [line | excerpt] pair can stand behind.
    supports: dict[tuple[str, str], set[int]] = field(default_factory=dict)
    ids: set[str] = field(default_factory=set)
    excerpts: set[str] = field(default_factory=set)

    def add(
        self, payload_text: str, result: Result, supports: dict[tuple[str, str], set[int]]
    ) -> None:
        for line in result.lines:
            self.lines.setdefault((line.id, line.excerpt_id), line)
        for pair, amounts in supports.items():
            self.supports.setdefault(pair, set()).update(amounts)
        self.ids.update(LINE_ID.findall(payload_text))
        self.excerpts.update(EXCERPT_ID.findall(payload_text))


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


Supports = dict[tuple[str, str], set[int]]


def tool_payload(result: Result) -> tuple[dict[str, Any], Supports]:
    """What the model sees from one calculation, and the amounts each line stands behind.

    Only the calculation goes to the model: the household's raw inputs (assets, medical costs,
    categorical status ...) stay on this server unless a line of the calculation shows them.
    """
    supports: Supports = {}
    lines = []
    # The allotment is the outcome of the last benefit step only (the minimum top-up, the floor,
    # or 30% of net income), never of the maximum allotment that comes before it.
    benefit_lines = [line for line in result.lines if line.kind == "benefit"]
    last_benefit = benefit_lines[-1] if benefit_lines else None
    for line in result.lines:
        amounts = supports.setdefault((line.id, line.excerpt_id), set())
        # A deduction may be stated as "$706.00" or, as the tool shows it, "-$706.00".
        amounts.update({line.amount_cents, abs(line.amount_cents)})
        if line is last_benefit and result.allotment_cents is not None:
            amounts.add(result.allotment_cents)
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
    }
    return payload, supports


# The tool takes no input: it always runs the household attached to the request, so no number
# the model writes ever reaches the calculator.
TOOL = {
    "name": TOOL_NAME,
    "description": (
        "Runs Recount's SNAP calculator on the household attached to the question and returns "
        "the monthly allotment with every line of the calculation. Each line has an id, a dollar "
        "amount, the regulation it rests on and a registry excerpt id with the excerpt's text. "
        "This is the only source of amounts. It takes no input."
    ),
    "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
}


def _user_prompt(question: str) -> str:
    return (
        f"The household is attached. Call {TOOL_NAME} to run the calculator on it.\n\n"
        f"<question>\n{question}\n</question>"
    )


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
    if UNCHECKABLE_AMOUNT.search(text) or FOREIGN_CODE.search(_IDS.sub(" ", text)):
        return unverified("it states an amount that is not in dollars and cents figures")
    for paragraph in text.splitlines():
        cited: set[int] = set()
        for pair in CITATION.findall(paragraph):
            cited |= seen.supports.get(pair, set())
        for stated, cents in _amounts(paragraph):
            if cents is None:
                return unverified(f"{stated} is not a dollars-and-cents amount")
            if not cited:
                return unverified("a statement of an amount has no citation")
            if cents not in cited:
                return unverified(f"{stated} is not an amount of the line cited beside it")
    if ELIGIBILITY.search(text):
        return unverified("it speaks of eligibility, which is a determination")
    if DECISION.search(text):
        return unverified("it announces a case decision")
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


def _amounts(paragraph: str) -> list[tuple[str, int | None]]:
    """Every amount stated in a paragraph, in cents; None when it is not dollars and cents.

    Every figure counts as an amount except those `NOT_MONEY` exempts (see above).
    """
    masked = _IDS.sub(lambda m: " " * len(m.group(0)), paragraph)
    masked = NOT_MONEY.sub(lambda m: " " * len(m.group(0)), masked)
    found: list[tuple[str, int | None]] = []
    for match in AMOUNT.finditer(masked):
        sign, whole, decimals, scale = match.groups()
        cents: int | None = None
        if len(decimals or "") <= 2 and not scale:
            cents = int(whole.replace(",", "")) * 100 + int((decimals or "").ljust(2, "0"))
            if sign:
                cents = -cents
        found.append((match.group(0).strip(), cents))
    return found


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
    if household is None:
        return _decline("no_household")  # nothing to run the calculator on: the model is not called
    log = transcript if transcript is not None else []
    messages: list[dict[str, Any]] = [{"role": "user", "content": _user_prompt(question)}]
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
                tools=[TOOL],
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
            # Whatever input the model sent is ignored: the attached household is the only one.
            try:
                result = calculator(household, options)
                payload, supports = tool_payload(result)
            except Exception as exc:  # the calculator itself failed: decline, never guess
                return _decline("tool_failed", type(exc).__name__, calls)
            text = json.dumps(payload, ensure_ascii=False)
            seen.add(text, result, supports)
            results.append({"type": "tool_result", "tool_use_id": use.id, "content": text})
        log.append({"role": "tool", "results": results})
        messages.append({"role": "user", "content": results})
    return _decline("incomplete", "the model did not finish", calls)


def _error(tool_use_id: str, message: str) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": message, "is_error": True}
