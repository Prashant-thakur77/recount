"""Ask Recount (T-033): answers come only from the calculator's cited lines, or it declines.

Every test uses a scripted fake client; nothing here reaches the network.
"""

from __future__ import annotations

from collections.abc import Iterator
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


def test_model_supplied_numbers_never_replace_an_attached_household() -> None:
    """The model asks for a richer household; the calculator still runs the attached one."""
    seen: list[Household] = []

    def spy(household: Household, options: Options) -> Result:
        seen.append(household)
        return calculate(household, options)

    forged = {"household": {**CBPP["household"], "earned_income_cents": 0}}
    client = FakeClient(_message(_tool(forged)), _message(_text(GOOD_ANSWER)))
    out = ask("Why?", HOUSEHOLD, OPTIONS, client, calculator=spy)
    assert seen == [HOUSEHOLD]
    assert out.status == "answered"


def test_without_an_attached_household_the_tool_takes_the_stated_facts() -> None:
    tool_input = {"household": dict(CBPP["household"]), "options": dict(CBPP.get("options", {}))}
    client = FakeClient(_message(_tool(tool_input)), _message(_text(GOOD_ANSWER)))
    out = ask("Three people, $1,779 earned ...", None, Options(), client)
    assert out.status == "answered"
    schema = client.requests[0]["tools"][0]["input_schema"]
    assert schema["required"] == ["household"]


def test_a_mistyped_household_gets_an_error_result_and_no_amounts() -> None:
    bad = {"household": {"fiscal_year": 2027, "unit_size": "three"}}
    client = FakeClient(_message(_tool(bad)), _message(_text(GOOD_ANSWER)))
    out = ask("Why?", None, Options(), client)
    error = client.requests[1]["messages"][-1]["content"][0]
    assert error["is_error"] is True
    assert out.status == "declined" and out.reason == "no_tool_call"


def test_the_request_asks_for_the_tool_with_capped_tokens() -> None:
    client = FakeClient(_message(_tool()), _message(_text(GOOD_ANSWER)))
    ask("Why?", HOUSEHOLD, OPTIONS, client)
    first = client.requests[0]
    assert first["model"] == "claude-opus-5-5"
    assert first["max_tokens"] <= 8000
    assert [t["name"] for t in first["tools"]] == [TOOL_NAME]
    assert "Never do arithmetic" in first["system"]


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


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("The deduction is $706.00 [SNAP.SHELTER_CAP | REG-273.9-d-6-ii].", "SNAP.SHELTER_CAP"),
        ("The deduction is $706.00 [SNAP.SHELTER_DED | REG-273.9-d-1].", "is not a line"),
        (f"The shelter deduction is $760.00 {SHELTER}.", "$760.00"),
        (f"The benefit is $100.00 below the maximum {SHELTER}.", "$100.00"),
        (f"The shelter deduction is $706.50 {SHELTER}.", "$706.50"),
        ("The shelter deduction is $706.00.", "cites no line"),
        (f"Net income is $448.00 {SHELTER}.\nThe maximum is $808.00.", "has no citation"),
        (f"See {SHELTER} and REG-273.17-a.", "REG-273.17-a"),
        (f"You are eligible for $673.00 {NET_30}.", "determination"),
        (f"The household does not qualify {SHELTER}.", "determination"),
        (f"You should ask to lower the allotment {SHELTER}.", "lowering"),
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


def test_amounts_from_the_household_facts_and_notes_are_allowed() -> None:
    answer = (
        f"Earned income of $1,779.00 is counted {SHELTER}.\n"
        f"Half of income, $577.00, is subtracted from costs of $1,283.00 {SHELTER}."
    )
    client = FakeClient(_message(_tool()), _message(_text(answer)))
    assert ask("Why?", HOUSEHOLD, OPTIONS, client).status == "answered"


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


def test_questions_are_rate_limited(fake: list[FakeClient]) -> None:
    codes = [http.post("/api/ask", json=BODY).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]
