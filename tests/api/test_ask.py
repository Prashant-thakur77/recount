"""Ask Recount (T-033): answers come only from the calculator's cited lines, or it declines.

Every test uses a scripted fake client; nothing here reaches the network.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from recount_engine import Household, Options, Result, calculate

from api.ask import MAX_TOOL_CALLS, TOOL_NAME, AskResponse, ask, dollars
from api.fixtures import fixture
from api.main import app
from api.routes import ask as ask_route

_CBPP = fixture("cbpp-3person-fy2027")
assert _CBPP is not None
CBPP: dict[str, Any] = _CBPP
HOUSEHOLD = Household(**CBPP["household"])
OPTIONS = Options(**CBPP.get("options", {}))
SHELTER = "[SNAP.SHELTER_DED | REG-273.9-d-6-ii]"
NET_30 = "[SNAP.NET_30PCT | REG-273.10-e-2-ii-A]"


def _text(text: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=text)


def _tool(tool_input: dict[str, Any] | None = None, name: str = TOOL_NAME) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", id="toolu_1", name=name, input=tool_input or {})


def _message(*blocks: SimpleNamespace, stop: str | None = None) -> SimpleNamespace:
    uses = any(b.type == "tool_use" for b in blocks)
    return SimpleNamespace(
        content=list(blocks),
        stop_reason=stop or ("tool_use" if uses else "end_turn"),
        usage=SimpleNamespace(output_tokens=100),
    )


class FakeClient:
    """Plays back scripted model turns and records every request."""

    def __init__(self, *turns: SimpleNamespace) -> None:
        self.turns = list(turns)
        self.requests: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.requests.append(kwargs)
        return self.turns.pop(0)


def _cbpp_lines() -> dict[str, Any]:
    result = calculate(HOUSEHOLD, OPTIONS)
    return {line.id: line for line in result.lines}


def test_the_cbpp_lines_used_below_are_real() -> None:
    lines = _cbpp_lines()
    assert lines["SNAP.SHELTER_DED"].excerpt_id == "REG-273.9-d-6-ii"
    assert lines["SNAP.SHELTER_DED"].amount_cents == -70600
    assert lines["SNAP.NET_30PCT"].excerpt_id == "REG-273.10-e-2-ii-A"
    assert calculate(HOUSEHOLD, OPTIONS).allotment_cents == 67300


GOOD_ANSWER = (
    f"The calculator works out $673.00 a month {NET_30}.\n"
    f"Shelter costs above half of income count as an excess shelter deduction of "
    f"$706.00 {SHELTER}."
)


# (a) with the tool: the answer comes back with its citations -------------------------------


def test_a_tool_call_then_a_cited_answer_is_returned() -> None:
    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
    out = ask("Why is the benefit $673?", HOUSEHOLD, OPTIONS, client)
    assert out.status == "answered"
    assert out.answer == GOOD_ANSWER
    assert out.tool_calls == 1
    assert [(c.line_id, c.excerpt_id) for c in out.citations] == [
        ("SNAP.NET_30PCT", "REG-273.10-e-2-ii-A"),
        ("SNAP.SHELTER_DED", "REG-273.9-d-6-ii"),
    ]
    shelter = out.citations[1]
    assert shelter.amount_cents == -70600
    assert shelter.excerpt.startswith("(ii) Excess shelter deduction.")


def test_the_tool_result_is_the_engine_output_in_dollars() -> None:
    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
    ask("Why?", HOUSEHOLD, OPTIONS, client)
    second = client.requests[1]["messages"]
    result_block = second[-1]["content"][0]
    assert result_block["type"] == "tool_result" and "is_error" not in result_block
    assert '"allotment_per_month": "$673.00"' in result_block["content"]
    assert '"amount": "-$706.00"' in result_block["content"]
    assert "costs $1,283.00 - half of income $577.00 = $706.00" in result_block["content"]
    # Only the calculation leaves the server, not the household's raw inputs.
    assert '"household"' not in result_block["content"]
    assert "categorically_eligible" not in result_block["content"]


def test_model_supplied_numbers_never_reach_the_calculator() -> None:
    """The model sends a different household; the calculator still runs the attached one."""
    seen: list[Household] = []

    def spy(household: Household, options: Options) -> Result:
        seen.append(household)
        return calculate(household, options)

    forged = {"household": {**CBPP["household"], "earned_income_cents": 0}}
    client = FakeClient(_message(_tool(forged)), _message(_text(GOOD_ANSWER)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client, calculator=spy)
    assert seen == [HOUSEHOLD]
    assert out.status == "answered"


def test_the_request_asks_for_the_tool_with_capped_tokens() -> None:
    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
    ask("Why?", HOUSEHOLD, OPTIONS, client)
    first = client.requests[0]
    assert first["model"] == "claude-opus-5-5"
    assert first["max_tokens"] <= 8000
    assert [t["name"] for t in first["tools"]] == [TOOL_NAME]
    assert "Never do arithmetic" in first["system"]
    assert first["tools"][0]["input_schema"] == {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }


def test_without_a_household_it_declines_without_calling_the_model() -> None:
    client = FakeClient()
    out = ask("Three people earning $1,779 a month: why $673?", None, Options(), client)
    assert out.status == "declined" and out.reason == "no_household"
    assert out.answer.startswith("I can't answer without running the calculator")
    assert client.requests == []


# (b) without the tool: decline --------------------------------------------------------------


def test_an_answer_without_a_tool_call_is_declined() -> None:
    client = FakeClient(_message(_text(GOOD_ANSWER)))
    out = ask("Why is the benefit $673?", HOUSEHOLD, OPTIONS, client)
    assert out.status == "declined"
    assert out.reason == "no_tool_call"
    assert out.answer.startswith("I can't answer without running the calculator")
    assert out.citations == []
    assert "$673.00" not in out.answer


# (c) a citation or amount not in the tool output: decline -----------------------------------


NET_INCOME = "[SNAP.NET_INCOME | REG-273.10-e-1-i-I]"
GROSS = "[SNAP.GROSS_INCOME | REG-273.10-e-1-i-A]"
MAXIMUM = "[SNAP.MAX_ALLOTMENT | REG-273.10-e-4-ii]"


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("The deduction is $706.00 [SNAP.SHELTER_CAP | REG-273.9-d-6-ii].", "SNAP.SHELTER_CAP"),
        ("The deduction is $706.00 [SNAP.SHELTER_DED | REG-273.9-d-1].", "is not a line"),
        (f"The shelter deduction is $760.00 {SHELTER}.", "$760.00"),
        (f"The benefit is $100.00 below the maximum {SHELTER}.", "$100.00"),
        (f"The shelter deduction is $706.50 {SHELTER}.", "$706.50"),
        (f"The shelter deduction is $706.567 {SHELTER}.", "not a dollars-and-cents amount"),
        (f"The shelter deduction is 760 dollars {SHELTER}.", "760 dollars"),
        ("The shelter deduction is $706.00.", "cites no line"),
        (f"Net income is $448.00 {NET_INCOME}.\nThe maximum is $808.00.", "has no citation"),
        # A real amount, but not of the line cited beside it.
        (f"30% of net income is $706.00 {NET_30}.", "not an amount of the line cited"),
        (f"The monthly amount is $673.00 {MAXIMUM}.", "not an amount of the line cited"),
        (f"See {SHELTER} and REG-273.17-a.", "REG-273.17-a"),
        (f"You are eligible for $673.00 {NET_30}.", "eligibility"),
        (f"The household does not qualify {SHELTER}.", "eligibility"),
        (f"This case is likely eligible {SHELTER}.", "eligibility"),
        (f"You should ask to lower the allotment {SHELTER}.", "lowering"),
        (f"Reporting a change could reduce the allotment {SHELTER}.", "lowering"),
        (f"The allotment could be lowered if costs fall {SHELTER}.", "lowering"),
        (f"To lower your benefit, report more costs {SHELTER}.", "lowering"),
        (f"Lower the allotment by reporting a change {SHELTER}.", "lowering"),
        (f"The agency has approved this household {SHELTER}.", "case decision"),
        (f"A denial would follow {SHELTER}.", "case decision"),
        (f"The allotment is -$673.00 {NET_30}.", "-$673.00"),
        (f"The deduction is seven hundred six dollars {SHELTER}.", "not in dollars and cents"),
        (f"The deduction is \u20ac706.00 {SHELTER}.", "not in dollars and cents"),
        # Amounts written without a "$" are amounts all the same.
        (f"The shelter deduction is 760.00 a month {SHELTER}.", "760.00"),
        (f"The shelter deduction is 760.00/month {SHELTER}.", "760.00"),
        (f"The shelter deduction is USD 760 {SHELTER}.", "USD 760"),
        (f"The shelter deduction is US$760.00 {SHELTER}.", "US$760.00"),
        (f"The shelter deduction is 760 {SHELTER}.", "760"),
        (f"The shelter deduction is 1,283.00 {NET_30}.", "1,283.00"),
        (f"The maximum is 808.00 a month.\nSee {SHELTER}.", "has no citation"),
        (f"The deduction is $706k {SHELTER}.", "not a dollars-and-cents amount"),
        (f"The deduction is 70600 cents {SHELTER}.", "not a dollars-and-cents amount"),
        (f"The deduction is fourteen dollars {SHELTER}.", "not in dollars and cents"),
        (f"The allotment is six hundred seventy-three a month {NET_30}.", "not in dollars"),
        (f"The deduction is 706\u00a2 {SHELTER}.", "not in dollars and cents"),
        (f"The deduction is INR 706 {SHELTER}.", "not in dollars and cents"),
        (f"The allotment is A$673.00 {NET_30}.", "not in dollars and cents"),
        (f"The allotment is C$ 673.00 {NET_30}.", "not in dollars and cents"),
        (f"The allotment is NZD 673.00 {NET_30}.", "not in dollars and cents"),
        (f"The allotment is 673.00 SGD {NET_30}.", "not in dollars and cents"),
        (f"The allotment is 673 Canadian dollars {NET_30}.", "not in dollars and cents"),
        # A figure the exemptions would skip is still an amount when money follows it.
        (f"A unit size of 760 dollars counts {SHELTER}.", "760 dollars"),
        (f"A household of 760 USD counts {SHELTER}.", "760 USD"),
        (f"Members aged 760 dollars count {SHELTER}.", "760 dollars"),
        (f"In 2026 dollars it is {SHELTER}.", "2026 dollars"),
        (f"Section 760.00 dollars applies {SHELTER}.", "760.00 dollars"),
        (f"The 760th dollar counts {SHELTER}.", "760"),
        (f"Members aged 760$ count {SHELTER}.", "760"),
        (f"Members aged 760 $ count {SHELTER}.", "760"),
        (f"Section 760k dollars applies {SHELTER}.", "not a dollars-and-cents amount"),
        (f"A unit size of 760 thousand counts {SHELTER}.", "not a dollars-and-cents amount"),
        (f"Members aged 760 buck count {SHELTER}.", "760"),
        ("", "empty"),
    ],
)  # fmt: skip
def test_an_unverifiable_answer_is_declined(answer: str, why: str) -> None:
    client = FakeClient(_message(_tool()), _message(_text(answer)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client)
    assert out.status == "declined", answer
    assert out.reason == "unverified"
    assert why in out.answer
    assert out.citations == []


def test_amounts_of_the_cited_lines_and_their_notes_are_allowed() -> None:
    answer = (
        f"Gross income is $1,779.00 {GROSS}.\n"
        f"Half of income, $577.00, is subtracted from costs of $1,283.00 {SHELTER}.\n"
        f"The calculator subtracts 30% of net income, $135.00, from the maximum of $808.00, "
        f"and each dollar of net income reduces the allotment {NET_30} {MAXIMUM}.\n"
        f"The shelter deduction, shown as -$706.00, is applied to lower net income, so a lower "
        f"net income means a higher benefit {SHELTER}."
    )
    client = FakeClient(_message(_tool()), _message(_text(answer)))
    assert ask("Why?", HOUSEHOLD, OPTIONS, client).status == "answered"


@pytest.mark.parametrize(
    "answer",
    [
        f"The shelter deduction is 706 dollars {SHELTER}.",
        f"The shelter deduction is USD 706.00 {SHELTER}.",
        f"The shelter deduction is 706.00 a month {SHELTER}.",
        # Figures that are not money: percentages, regulations, years, sizes, ages, dates.
        f"For 3 people in FY2027, 7 CFR 273.9(d)(6)(ii) and section 273.9 count costs above "
        f"50% of income, for a household of 3 with members aged 60 or older, from "
        f"October 1, 2026: $706.00 {SHELTER}.",
    ],
)
def test_amounts_without_a_dollar_sign_are_checked_and_pass_when_cited(answer: str) -> None:
    client = FakeClient(_message(_tool()), _message(_text(answer)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client)
    assert out.status == "answered", out.answer


# (d) the tool fails: decline ----------------------------------------------------------------


def test_a_failing_calculator_is_a_decline_never_a_guess() -> None:
    def broken(household: Household, options: Options) -> Result:
        raise RuntimeError("parameters missing")

    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client, calculator=broken)
    assert out.status == "declined"
    assert out.reason == "tool_failed"
    assert out.answer.startswith("I can't answer without running the calculator")
    assert len(client.requests) == 1  # the model never got a second turn to guess


def test_an_unknown_tool_is_an_error_and_cannot_answer() -> None:
    client = FakeClient(_message(_tool(name="calculator")), _message(_text(GOOD_ANSWER)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client)
    assert out.status == "declined" and out.reason == "no_tool_call"


def test_tool_calls_are_capped() -> None:
    turns = [_message(_tool()) for _ in range(MAX_TOOL_CALLS + 1)]
    out = ask("Why?", HOUSEHOLD, OPTIONS, FakeClient(*turns))
    assert out.status == "declined" and out.reason == "incomplete"


def test_each_call_gets_the_time_left_and_a_slow_conversation_declines() -> None:
    ticks = iter([0, 0, 24])  # start, before call 1, before call 2: only 1 second is left

    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client, clock=lambda: next(ticks))
    assert client.requests[0]["timeout"] == 25
    assert len(client.requests) == 1
    assert out.status == "declined" and out.reason == "incomplete"
    assert "ran out of time" in out.answer


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_a_refusal_or_cut_off_answer_is_declined(stop: str) -> None:
    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER), stop=stop))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client)
    assert out.status == "declined" and out.reason == "incomplete"


def test_an_unreachable_model_is_a_decline() -> None:
    import anthropic
    import httpx2

    class Down(FakeClient):
        def create(self, **kwargs: Any) -> SimpleNamespace:
            raise anthropic.APIConnectionError(
                request=httpx2.Request("POST", "https://example.invalid")
            )

    out = ask("Why?", HOUSEHOLD, OPTIONS, Down())
    assert out.status == "declined" and out.reason == "unavailable"


def test_dollars_formats_integer_cents() -> None:
    assert dollars(70600) == "$706.00"
    assert dollars(-70600) == "-$706.00"
    assert dollars(177905) == "$1,779.05"
    assert dollars(0) == "$0.00"


# (e) the HTTP route --------------------------------------------------------------------------

http = TestClient(app)


@pytest.fixture
def no_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[FakeClient]]:
    made: list[FakeClient] = []

    def factory() -> FakeClient:
        client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
        made.append(client)
        return client

    app.dependency_overrides[ask_route.get_client] = factory
    ask_route.limiter.reset()
    yield made
    app.dependency_overrides.clear()
    ask_route.limiter.reset()


BODY = {
    "question": "Why is this benefit $673.00 and not more?",
    "household": CBPP["household"],
    "options": CBPP.get("options", {}),
}


@pytest.mark.usefixtures("no_key")
def test_without_a_key_the_route_says_so_with_503() -> None:
    response = http.post("/api/ask", json=BODY)
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_configured"
    assert "not configured" in body["message"]
    assert "answer" not in body


def test_an_empty_key_counts_as_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  ")
    assert http.post("/api/ask", json=BODY).status_code == 503


def test_the_route_returns_a_checked_answer(fake: list[FakeClient]) -> None:
    response = http.post("/api/ask", json=BODY)
    assert response.status_code == 200
    body = AskResponse.model_validate(response.json())
    assert body.status == "answered"
    assert {c.line_id for c in body.citations} == {"SNAP.NET_30PCT", "SNAP.SHELTER_DED"}
    assert "not legal advice" in body.notice


@pytest.mark.parametrize(
    "body",
    [
        {**BODY, "question": ""},
        {**BODY, "question": "   "},
        {**BODY, "question": "x" * 1001},
        {**BODY, "extra": 1},
        {**BODY, "household": {**CBPP["household"], "unit_size": 0}},
        {**BODY, "household": {**CBPP["household"], "earned_income_cents": 1.5}},
    ],
)
def test_oversized_or_malformed_questions_are_rejected(
    fake: list[FakeClient], body: dict[str, Any]
) -> None:
    assert http.post("/api/ask", json=body).status_code == 422
    assert all(not client.requests for client in fake)  # the model is never called


def test_each_caller_is_rate_limited_without_blocking_others(fake: list[FakeClient]) -> None:
    first = {"X-Forwarded-For": "198.51.100.7"}
    codes = [http.post("/api/ask", json=BODY, headers=first).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    # A spoofed first entry does not make a new caller: AWS appends the real address last.
    spoofed = {"X-Forwarded-For": "203.0.113.1, 198.51.100.7"}
    assert http.post("/api/ask", json=BODY, headers=spoofed).status_code == 429
    other = {"X-Forwarded-For": "198.51.100.8"}
    assert http.post("/api/ask", json=BODY, headers=other).status_code == 200


def test_the_process_has_a_ceiling_across_callers(fake: list[FakeClient]) -> None:
    codes = [
        http.post("/api/ask", json=BODY, headers={"X-Forwarded-For": f"192.0.2.{n}"}).status_code
        for n in range(ask_route.ASKS_PER_MINUTE + 1)
    ]
    assert codes == [200] * ask_route.ASKS_PER_MINUTE + [429]


def test_a_question_without_a_household_is_declined_without_the_model(
    fake: list[FakeClient],
) -> None:
    body = {"question": "Why is my benefit $216?"}
    response = http.post("/api/ask", json=body)
    assert response.status_code == 200
    assert response.json()["reason"] == "no_household"
    assert all(not client.requests for client in fake)


@pytest.mark.usefixtures("fake")
def test_on_lambda_without_an_instance_cap_it_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "recount")
    monkeypatch.delenv(ask_route.INSTANCES_ENV, raising=False)
    response = http.post("/api/ask", json=BODY)
    assert response.status_code == 503
    assert response.json()["status"] == "not_configured"
    assert ask_route.INSTANCES_ENV in response.json()["message"]


@pytest.mark.parametrize("value", ["0", "31", "five", "-1", "2.5", "\u00b2"])
def test_an_invalid_instance_cap_fails_closed(
    fake: list[FakeClient], monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(ask_route.INSTANCES_ENV, value)
    assert http.post("/api/ask", json=BODY).status_code == 503
    assert all(not client.requests for client in fake)  # the model is never called


def test_each_environment_takes_its_share_of_the_limits(
    fake: list[FakeClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "recount")
    monkeypatch.setenv(ask_route.INSTANCES_ENV, "5")
    caller = {"X-Forwarded-For": "198.51.100.7"}
    assert [http.post("/api/ask", json=BODY, headers=caller).status_code for _ in range(2)] == [
        200,
        429,
    ]
    codes = [
        http.post("/api/ask", json=BODY, headers={"X-Forwarded-For": f"192.0.2.{n}"}).status_code
        for n in range(6)
    ]
    assert codes == [200] * 5 + [429]  # 30 a minute across 5 environments: 6 in each


@pytest.mark.parametrize("instances", range(1, ask_route.ASKS_PER_MINUTE + 1))
def test_the_shares_never_add_up_to_more_than_the_ceiling(instances: int) -> None:
    total, per_caller = ask_route.process_limits(instances)
    assert total >= 1 and instances * total <= ask_route.ASKS_PER_MINUTE
    assert per_caller >= 1
    if instances <= ask_route.ASKS_PER_CALLER_PER_MINUTE:
        assert instances * per_caller <= ask_route.ASKS_PER_CALLER_PER_MINUTE


def test_the_infra_script_sets_the_variable_the_route_reads() -> None:
    script = (Path(__file__).resolve().parents[2] / "infra" / "ask-limits.sh").read_text()
    assert ask_route.INSTANCES_ENV in script
    assert "put-function-concurrency" in script


def test_rejected_callers_are_not_tracked() -> None:
    limiter = ask_route._Limiter(total=2, per_caller=1)
    assert limiter.allow("a") and limiter.allow("b")
    assert not limiter.allow("c")  # the process ceiling: c is turned away before it is recorded
    assert set(limiter._callers) == {"a", "b"}
