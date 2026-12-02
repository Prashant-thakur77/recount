"""E6: prompt rendering, answer parsing and scoring, with no model calls."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from recount_engine import Household, Options

from evals import e6_llm_baseline as e6

ROOT = Path(__file__).resolve().parents[2]
QC = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"
needs_qc = pytest.mark.skipif(
    not QC.exists() and not os.environ.get("RECOUNT_REQUIRE_QC"),
    reason="QC FY2024 file not downloaded (make qc-download)",
)


def _household(**overrides: Any) -> Household:
    values: dict[str, Any] = {
        "fiscal_year": 2024, "area": "contiguous", "unit_size": 3,
        "elderly_or_disabled_members": 1, "earned_income_cents": 163700,
        "unearned_income_cents": 50000, "dependent_care_cents": 1250,
        "child_support_paid_cents": 0, "medical_expenses_cents": 16500,
        "shelter_costs_cents": 191200, "homeless_shelter_deduction": False,
        "assets_cents": None, "categorically_eligible": True,
    }  # fmt: skip
    return Household(**{**values, **overrides})


def _unit(unit_id: str, fsben: int, engine: int, outcome: str = "exact") -> e6.SampledUnit:
    return e6.SampledUnit(unit_id, _household(), Options(), fsben, engine, outcome)


# ---------------------------------------------------------------- prompt


def test_the_committed_prompt_has_a_system_prompt_and_a_message_template() -> None:
    system, template = e6.load_prompt()
    assert "no tools" in system
    assert "fiscal year 2024" in template and "48 contiguous States" in template
    assert "ALLOTMENT: $<dollars>.<cents>" in template
    assert "FSBEN" not in system + template


def test_rendering_states_every_engine_input_in_dollars_and_cents() -> None:
    _, template = e6.load_prompt()
    text = e6.render(template, _household(), Options(child_support="deduction"))
    for expected in (
        "People in the SNAP unit: 3",
        "elderly (60 or older) or disabled: 1",
        "Gross earned income: $1,637.00",
        "Gross unearned income: $500.00",
        "Dependent care costs paid: $12.50",
        "child support paid: $0.00",
        "$35 threshold): $165.00",
        "actual utility costs): $1,912.00",
        "homeless shelter deduction: no",
        "Countable resources (assets): not recorded",
        "broad-based categorical eligibility): yes",
    ):
        assert expected in text
    assert "{" not in text and "}" not in text


def test_rendering_marks_unknown_and_negative_facts() -> None:
    _, template = e6.load_prompt()
    text = e6.render(
        template,
        _household(categorically_eligible=None, assets_cents=0, homeless_shelter_deduction=True),
        Options(),
    )
    assert "eligibility): not recorded" in text
    assert "(assets): $0.00" in text
    assert "homeless shelter deduction: yes" in text
    no = e6.render(template, _household(categorically_eligible=False), Options())
    assert "eligibility): no" in no


@pytest.mark.parametrize(
    ("household", "options"),
    [
        (_household(area="hawaii"), Options()),
        (_household(fiscal_year=2027), Options()),
        (_household(utilities="state_sua"), Options()),
        (_household(initial_month=True), Options()),
        (_household(), Options(net_30pct_rounding="round_allotment_down")),
        (_household(child_support_paid_cents=100), Options(child_support="exclusion")),
    ],
)
def test_rendering_refuses_facts_the_prompt_cannot_state(
    household: Household, options: Options
) -> None:
    _, template = e6.load_prompt()
    with pytest.raises(ValueError):
        e6.render(template, household, options)


def test_a_prompt_file_without_two_blocks_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "prompt.md"
    bad.write_text("```text\nonly one\n```\n", encoding="utf-8")
    with pytest.raises(ValueError, match="two"):
        e6.load_prompt(bad)


# ---------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("Working...\nALLOTMENT: $217.00", 21700),
        ("ALLOTMENT: $1,751.00\n\n", 175100),
        ("ALLOTMENT: $1751.05", 175105),
        ("steps\n**ALLOTMENT: $23.00**", 2300),
        ("steps\n`ALLOTMENT: $0.00`", 0),
        ("ALLOTMENT:$45.10", 4510),
    ],
)
def test_parse_reads_the_final_line(text: str, cents: int) -> None:
    assert e6.parse_answer(text) == cents


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "   \n  ",
        "The allotment is $217.",
        "ALLOTMENT: $217.00\nHope this helps.",
        "ALLOTMENT: $217",
        "ALLOTMENT: 217.00",
        "ALLOTMENT: $217.0",
        "ALLOTMENT: $200.00 to $217.00",
        "ALLOTMENT: $-5.00",
        "ALLOTMENT: $1,75.00",
        "allotment: $217.00",
        "ALLOTMENT: $217.00 per month",
    ],
)
def test_malformed_answers_are_unparseable(text: str | None) -> None:
    assert e6.parse_answer(text) is None


# ---------------------------------------------------------------- sampling


def test_draw_is_deterministic_sorted_and_without_replacement() -> None:
    ids = [str(n) for n in range(1, 1001)]
    first = e6.draw(ids, seed=7, size=50)
    assert first == e6.draw(reversed(ids), seed=7, size=50)
    assert first == sorted(first, key=int) and len(set(first)) == 50
    assert first != e6.draw(ids, seed=8, size=50)


@needs_qc
def test_the_committed_sample_redraws_from_the_published_seed() -> None:
    sample, units = e6.load_sample()
    assert sample["seed"] == e6.SEED and len(units) == e6.SAMPLE_SIZE == 200
    assert all(u.household.area == "contiguous" for u in units)


@needs_qc
def test_a_tampered_sample_is_refused(tmp_path: Path) -> None:
    sample = json.loads(e6.SAMPLE.read_text(encoding="utf-8"))
    sample["unit_ids"][0] = "1"
    bad = tmp_path / "sample.json"
    bad.write_text(json.dumps(sample), encoding="utf-8")
    with pytest.raises(ValueError, match="committed unit ids"):
        e6.load_sample(bad)


# ---------------------------------------------------------------- scoring


def test_metrics_count_unparseable_answers_as_wrong() -> None:
    truth = {"1": 21700, "2": 2300, "3": 50000, "4": 10000}
    answers: dict[str, int | None] = {"1": 21700, "2": 2700, "3": 48000, "4": None}
    m = e6.metrics(answers, truth)
    assert m["units"] == 4 and m["parsed"] == 3 and m["unparseable"] == 1
    assert m["exact_matches"] == 1 and m["exact_match_rate"] == 0.25
    assert m["within_5_dollars"] == 2 and m["within_5_dollars_rate"] == 0.5
    assert m["mean_absolute_error_cents"] == 800  # (0 + 400 + 2000) / 3
    assert m["mean_signed_error_cents"] == -533  # (0 + 400 - 2000) / 3, half away from zero
    assert m["max_absolute_error_cents"] == 2000
    assert m["below_fsben"] == 1 and m["above_fsben"] == 1


def test_mean_cents_rounds_half_away_from_zero_in_integers() -> None:
    assert e6.mean_cents([]) is None
    assert e6.mean_cents([1, 2]) == 2 and e6.mean_cents([-1, -2]) == -2
    assert e6.mean_cents([1, 1, 2]) == 1


def test_harm_direction_against_the_engine() -> None:
    engine = {"1": 20000, "2": 20000, "3": 20000, "4": 20000}
    llm: dict[str, int | None] = {"1": 19900, "2": 20000, "3": 20100, "4": None}
    h = e6.harm(llm, engine)
    assert h["llm_pays_less_than_engine"] == 1 and h["llm_pays_less_than_engine_rate"] == 0.25
    assert h["llm_pays_more_than_engine"] == 1 and h["llm_equals_engine"] == 1
    assert h["llm_unparseable"] == 1


def _records(texts: dict[str, str | None], messages: dict[str, str]) -> dict[str, dict[str, Any]]:
    return {
        k: {
            "id": k,
            "message_sha256": hashlib.sha256(messages[k].encode()).hexdigest(),
            "response_sha256": None if text is None else "0" * 64,
            "answer_text": text,
            "answer_model": "model-x",
            "model_output_tokens": {"model-x": 10},
            "problems": [] if text is not None else ["timed out"],
        }
        for k, text in texts.items()
    }


def _evaluate(texts: dict[str, str | None], prompt_sha: str = "p") -> dict[str, Any]:
    units = [_unit("1", 21700, 21700), _unit("2", 2300, 2400, "earned rounding")]
    messages = {"1": "m1", "2": "m2"}
    sample = {"method": "m", "seed": 1, "size": 2, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    meta = {"prompt_sha256": "p", "model_requested": "model-x", "cli_version": "1.0"}
    return e6.evaluate(sample, units, _records(texts, messages), meta, prompt_sha, messages)


def test_evaluate_scores_both_answerers_and_computes_the_headline() -> None:
    report = _evaluate({"1": "x\nALLOTMENT: $217.00", "2": "ALLOTMENT: $20.00"})
    assert report["status"] == "COMPLETE"
    assert report["llm"]["exact_matches"] == 1 and report["engine"]["exact_matches"] == 1
    assert report["llm_vs_engine"]["llm_pays_less_than_engine"] == 1
    assert report["by_e1_outcome"]["earned rounding"] == {
        "units": 1,
        "engine_exact": 0,
        "llm_exact": 0,
    }
    headline = {h["label"]: h for h in report["headline"]}
    gap = headline["Engine exact-match rate minus LLM exact-match rate"]
    assert gap["value"] == 0.0 and gap["met"] is False
    assert headline["Model id"] == {"label": "Model id", "value": "model-x", "unit": "text"}
    assert all(h["unit"] in {"rate", "count", "cents", "text"} for h in report["headline"])
    assert report["llm_misses"]["units"] == 1
    assert report["output_tokens_by_model"] == {"model-x": {"calls": 2, "output_tokens": 20}}


def test_a_missing_response_makes_the_report_incomplete_not_better() -> None:
    report = _evaluate({"1": "ALLOTMENT: $217.00", "2": None})
    assert report["status"] == "INCOMPLETE" and report["incomplete_units"] == ["2"]
    assert report["llm"]["unparseable"] == 1 and report["llm"]["exact_match_rate"] == 0.5
    assert report["call_errors"] == {"timed out": 1}


def test_a_response_hash_without_answer_text_is_incomplete() -> None:
    units = [_unit("1", 21700, 21700), _unit("2", 2300, 2400)]
    messages = {"1": "m1", "2": "m2"}
    records = _records({"1": "ALLOTMENT: $217.00", "2": "ALLOTMENT: $23.00"}, messages)
    records["2"]["answer_text"] = None
    sample = {"method": "m", "seed": 1, "size": 2, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    meta = {"prompt_sha256": "p", "model_requested": "model-x"}
    report = e6.evaluate(sample, units, records, meta, "p", messages)
    assert report["status"] == "INCOMPLETE" and report["incomplete_units"] == ["2"]
    assert not e6.answered(records["2"]) and e6.answered(records["1"])


def test_answers_from_another_prompt_are_refused() -> None:
    with pytest.raises(ValueError, match="different prompt"):
        _evaluate({"1": "ALLOTMENT: $217.00", "2": "ALLOTMENT: $23.00"}, prompt_sha="other")


# ---------------------------------------------------------------- the call (faked)


def _raw(**overrides: Any) -> dict[str, Any]:
    raw = {
        "is_error": False, "subtype": "success", "num_turns": 1, "permission_denials": [],
        "usage": {"output_tokens": 50,
                  "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}},
        "modelUsage": {"model-x": {"outputTokens": 50, "inputTokens": 2,
                                   "cacheCreationInputTokens": 1528, "cacheReadInputTokens": 0}},
        "result": "ALLOTMENT: $1.00",
    }  # fmt: skip
    return {**raw, **overrides}


def test_response_checks_reject_tools_errors_and_another_model() -> None:
    assert e6.response_problems(_raw(), "model-x") == []
    assert e6.response_problems(_raw(num_turns=3), "model-x")
    assert e6.response_problems(_raw(is_error=True), "model-x")
    assert e6.response_problems(_raw(permission_denials=[{"tool": "Bash"}]), "model-x")
    used = _raw(usage={"output_tokens": 50, "server_tool_use": {"web_search_requests": 1}})
    assert e6.response_problems(used, "model-x")
    assert e6.response_problems(_raw(), "model-y")


def test_cli_command_disables_every_tool() -> None:
    command = e6.cli_command("cli", "model-x", "system")
    assert command[command.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in command and "--safe-mode" in command
    assert command[command.index("--model") + 1] == "model-x"


def test_cli_command_loads_no_settings_files() -> None:
    command = e6.cli_command("cli", "model-x", "system")
    assert command[command.index("--setting-sources") + 1] == ""
    assert command[-2:] == ["--system-prompt", "system"]


def test_a_response_without_answer_text_is_not_an_answer() -> None:
    for raw in (_raw(result=None), _raw(result="  \n"), _raw(result=7)):
        assert any("no answer text" in p for p in e6.response_problems(raw, "model-x"))
    missing = _raw()
    del missing["result"]
    assert any("no answer text" in p for p in e6.response_problems(missing, "model-x"))


def test_ask_retries_then_returns_a_clean_answer() -> None:
    replies = [
        subprocess.CompletedProcess([], 1, b"", b"rate limited"),
        subprocess.CompletedProcess([], 0, json.dumps(_raw(is_error=True)).encode(), b""),
        subprocess.CompletedProcess([], 0, json.dumps(_raw()).encode(), b""),
    ]
    sleeps: list[float] = []

    def runner(command: list[str], stdin: str, cwd: Path) -> subprocess.CompletedProcess[bytes]:
        assert stdin == "message" and not any(cwd.iterdir())
        return replies.pop(0)

    raw_bytes, raw, problems, attempts = e6.ask(
        ["cli"], "message", "model-x", runner, sleeps.append
    )
    assert raw is not None and raw["result"] == "ALLOTMENT: $1.00" and raw_bytes
    assert problems == [] and attempts == 3 and sleeps == [30, 90]


def test_ask_gives_up_with_the_error_after_the_last_attempt() -> None:
    def runner(command: list[str], stdin: str, cwd: Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 1, b"", b"command not found")

    raw_bytes, raw, problems, attempts = e6.ask(["cli"], "m", "model-x", runner, lambda s: None)
    assert raw_bytes is None and raw is None and attempts == e6.MAX_ATTEMPTS
    assert "command not found" in problems[0]


def test_answer_records_hash_the_raw_response() -> None:
    raw = _raw()
    raw_bytes = json.dumps(raw).encode()
    record = e6.answer_record("7", "msg", raw_bytes, raw, [], 1)
    assert record["response_sha256"] == hashlib.sha256(raw_bytes).hexdigest()
    assert record["message_sha256"] == hashlib.sha256(b"msg").hexdigest()
    assert record["answer_text"] == "ALLOTMENT: $1.00"
    assert record["model_output_tokens"] == {"model-x": 50}
    assert record["answer_model"] == "model-x"
    assert record["model_input_tokens"] == {"model-x": 1530}


def test_misses_list_every_unit_the_llm_got_wrong_with_its_size() -> None:
    units = [
        _unit("1", 21700, 21700),
        _unit("2", 2300, 2300),
        _unit("3", 50000, 50000),
        _unit("4", 10000, 10000),
        _unit("5", 0, 0),
    ]
    llm: dict[str, int | None] = {"1": 21800, "2": 0, "3": 50400, "4": None, "5": 0}
    m = e6.misses(units, llm)
    assert m["units"] == 4 and [r["id"] for r in m["rows"]] == ["1", "2", "3", "4"]
    assert m["by_size"] == {"$1 or less": 1, "over $1 to $5": 1, "over $5": 1, "unparseable": 1}
    assert m["llm_pays_nothing_where_fsben_pays"] == 1
    assert m["llm_pays_where_fsben_pays_nothing"] == 0


def test_the_answer_model_is_the_one_that_wrote_the_answer_turn() -> None:
    side = _raw(modelUsage={"model-x": {"outputTokens": 50}, "side": {"outputTokens": 20}})
    assert e6.answer_model(side) == "model-x"
    assert e6.response_problems(side, "model-x") == []
    swapped = _raw(modelUsage={"model-x": {"outputTokens": 20}, "side": {"outputTokens": 50}})
    assert e6.answer_model(swapped) == "side"
    assert any("answer turn" in p for p in e6.response_problems(swapped, "model-x"))
    assert e6.answer_model(None) is None
    assert e6.answer_model(_raw(usage={"output_tokens": 0})) is None


def test_answers_from_another_model_are_refused_when_scoring() -> None:
    units = [_unit("1", 21700, 21700)]
    messages = {"1": "m1"}
    records = _records({"1": "ALLOTMENT: $217.00"}, messages)
    records["1"]["answer_model"] = "model-y"
    sample = {"method": "m", "seed": 1, "size": 1, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    meta = {"prompt_sha256": "p", "model_requested": "model-x"}
    with pytest.raises(ValueError, match="not written by model-x"):
        e6.evaluate(sample, units, records, meta, "p", messages)


def test_a_resumed_run_cannot_mix_models() -> None:
    records = _records({"1": "ALLOTMENT: $1.00"}, {"1": "m"})
    e6.refuse_another_model(records, {"model_requested": "model-x"}, "model-x")
    e6.refuse_another_model({}, {}, "model-y")
    with pytest.raises(ValueError, match="move"):
        e6.refuse_another_model(records, {"model_requested": "model-x"}, "model-y")
    with pytest.raises(ValueError, match=r"run\.json records a run of model-x"):
        e6.refuse_another_model({}, {"model_requested": "model-x"}, "model-y")


def test_a_resumed_run_cannot_mix_prompts() -> None:
    messages = {"1": "m1", "2": "m2"}
    records = _records({"1": "ALLOTMENT: $1.00"}, messages)
    e6.refuse_another_prompt(records, {"prompt_sha256": "p"}, "p", messages)
    e6.refuse_another_prompt({}, {}, "p", messages)
    with pytest.raises(ValueError, match=r"run\.json records prompt\.md p"):
        e6.refuse_another_prompt(records, {"prompt_sha256": "p"}, "q", messages)
    with pytest.raises(ValueError, match="1 answers were asked with a different message"):
        e6.refuse_another_prompt(records, {"prompt_sha256": "p"}, "p", {"1": "new", "2": "m2"})


def test_side_requests_of_the_cli_are_reported_apart_from_the_answer() -> None:
    units = [_unit("1", 21700, 21700), _unit("2", 2300, 2400)]
    messages = {"1": "m1", "2": "m2"}
    records = _records({"1": "ALLOTMENT: $217.00", "2": "ALLOTMENT: $23.00"}, messages)
    for record, (answer_in, side_in) in zip(
        records.values(), ((1500, 1770), (1520, 1792)), strict=True
    ):
        record["model_output_tokens"] = {"model-x": 10, "side": 3}
        record["model_input_tokens"] = {"model-x": answer_in, "side": side_in}
    sample = {"method": "m", "seed": 1, "size": 2, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    meta = {"prompt_sha256": "p", "model_requested": "model-x", "command": ["cli", "-p"]}
    report = e6.evaluate(sample, units, records, meta, "p", messages)
    assert report["model_id"] == "model-x" and report["answers_by_model"] == {"model-x": 2}
    assert report["answer_request_input_tokens"] == {"min": 1500, "max": 1520}
    assert report["side_requests"] == {
        "side": {
            "sessions": 2,
            "input_tokens": 3562,
            "output_tokens": 6,
            "input_tokens_more_than_answer_request": {"min": 270, "max": 272},
            "input_larger_than_answer_request_in_every_session": True,
        }
    }
    caveats = " ".join(report["run_caveats"])
    assert "--setting-sources" in caveats and "side" in caveats


def test_a_run_with_no_settings_files_and_no_side_requests_has_no_caveats() -> None:
    report = _evaluate({"1": "ALLOTMENT: $217.00", "2": "ALLOTMENT: $23.00"})
    assert report["side_requests"] == {} and report["run_caveats"] == [
        "run.json records no command, so how the model was called cannot be checked."
    ]
    units = [_unit("1", 21700, 21700)]
    messages = {"1": "m1"}
    records = _records({"1": "ALLOTMENT: $217.00"}, messages)
    sample = {"method": "m", "seed": 1, "size": 1, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    command = e6.cli_command("cli", "model-x", "s")
    meta = {"prompt_sha256": "p", "model_requested": "model-x", "command": command}
    assert e6.evaluate(sample, units, records, meta, "p", messages)["run_caveats"] == []


def test_make_help_lists_the_e6_targets() -> None:
    done = subprocess.run(["make", "-s", "help"], cwd=ROOT, capture_output=True, text=True)
    names = {line.split()[0] for line in done.stdout.splitlines() if line.strip()}
    assert {"e6", "e6-run", "eval"} <= names


def test_a_resumed_run_cannot_mix_commands() -> None:
    records = _records({"1": "ALLOTMENT: $1.00", "2": None}, {"1": "m", "2": "m2"})
    old = {"command": ["cli", "-p", "--safe-mode"]}
    new = ["cli", "-p", "--safe-mode", "--setting-sources", ""]
    e6.refuse_another_command(records, {"command": new}, new)
    e6.refuse_another_command(records, {}, new)
    e6.refuse_another_command({"2": records["2"]}, old, new)  # nothing answered yet
    with pytest.raises(ValueError, match="another command"):
        e6.refuse_another_command(records, old, new)


def _fake_run_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, units: list[e6.SampledUnit],
    records: dict[str, dict[str, Any]], meta: dict[str, Any] | None,
) -> tuple[Path, list[dict[str, dict[str, Any]]]]:  # fmt: skip
    run_json = tmp_path / "run.json"
    if meta is not None:
        run_json.write_text(json.dumps(meta), encoding="utf-8")
    written: list[dict[str, dict[str, Any]]] = []

    def no_call(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no CLI call expected")

    monkeypatch.setattr(e6, "load_sample", lambda *a, **k: ({}, units))
    monkeypatch.setattr(e6, "read_answers", lambda *a, **k: records)
    monkeypatch.setattr(e6, "write_answers", lambda r, *a, **k: written.append(dict(r)))
    monkeypatch.setattr(e6, "E6_DIR", tmp_path)
    monkeypatch.setattr(e6, "RUN", run_json)
    monkeypatch.setattr(e6, "LOCK", tmp_path / ".run.lock")
    monkeypatch.setattr(e6, "RESPONSES", tmp_path / "responses")
    monkeypatch.setattr(e6, "cli_version", lambda cli: "1.0")
    monkeypatch.setattr(e6, "ask", no_call)
    return run_json, written


def _message(unit: e6.SampledUnit) -> str:
    _, template = e6.load_prompt()
    return e6.render(template, unit.household, unit.options)


def _meta(command: list[str]) -> dict[str, Any]:
    return {
        "model_requested": "model-x",
        "prompt_sha256": hashlib.sha256(e6.PROMPT.read_bytes()).hexdigest(),
        "command": command,
        "cli_version": "1.0",
    }


def test_a_run_with_nothing_to_ask_leaves_the_run_record_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    units = [_unit("1", 21700, 21700)]
    records = _records({"1": "ALLOTMENT: $217.00"}, {"1": _message(units[0])})
    old_command = ["cli", "-p", "--safe-mode", "--system-prompt", "<x>"]
    run_json, written = _fake_run_setup(tmp_path, monkeypatch, units, records, _meta(old_command))
    before = run_json.read_bytes()
    assert e6.run("cli", "model-x", 1) == 0
    assert run_json.read_bytes() == before and written == []


def test_a_resume_with_another_command_is_refused_before_any_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    units = [_unit("1", 21700, 21700), _unit("2", 2300, 2300)]
    records = _records({"1": "ALLOTMENT: $217.00"}, {"1": _message(units[0])})
    old_command = ["cli", "-p", "--safe-mode", "--system-prompt", "<x>"]
    _fake_run_setup(tmp_path, monkeypatch, units, records, _meta(old_command))
    with pytest.raises(ValueError, match="another command"):
        e6.run("cli", "model-x", 1)


def test_an_interrupted_run_has_already_recorded_its_prompt_and_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    units = [_unit("1", 21700, 21700)]
    run_json, _ = _fake_run_setup(tmp_path, monkeypatch, units, {}, None)

    def interrupted(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(e6, "ask", interrupted)
    with pytest.raises(KeyboardInterrupt):
        e6.run("cli", "model-x", 1)
    meta = json.loads(run_json.read_text(encoding="utf-8"))
    assert meta["prompt_sha256"] == hashlib.sha256(e6.PROMPT.read_bytes()).hexdigest()
    assert "--setting-sources" in meta["command"] and "finished_utc" not in meta


def test_a_unit_asked_again_keeps_its_earlier_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    units = [_unit("1", 21700, 21700)]
    message = _message(units[0])
    records = _records({"1": None}, {"1": message})
    records["1"]["attempts"] = 4
    _, written = _fake_run_setup(tmp_path, monkeypatch, units, records, None)
    raw = _raw(result="ALLOTMENT: $217.00")
    monkeypatch.setattr(e6, "ask", lambda *a, **k: (json.dumps(raw).encode(), raw, [], 1))
    assert e6.run("cli", "model-x", 1) == 0
    record = written[-1]["1"]
    assert record["attempts"] == 5 and record["earlier_problems"] == ["timed out"]
    assert record["problems"] == [] and record["answer_text"] == "ALLOTMENT: $217.00"


def test_a_second_runner_is_refused_while_one_holds_the_lock(tmp_path: Path) -> None:
    lock = tmp_path / ".run.lock"
    with e6.run_lock(lock), pytest.raises(ValueError, match="another E6 run"):  # noqa: SIM117
        with e6.run_lock(lock):
            pass
    with e6.run_lock(lock):
        pass


def test_answers_are_written_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "answers.jsonl"
    e6.write_answers({"2": {"id": "2"}, "10": {"id": "10"}}, path)
    assert path.read_text(encoding="utf-8") == '{"id": "2"}\n{"id": "10"}\n'

    def crash(src: Any, dst: Any) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", crash)
    with pytest.raises(OSError):
        e6.write_answers({"3": {"id": "3"}}, path)
    assert path.read_text(encoding="utf-8") == '{"id": "2"}\n{"id": "10"}\n'


def test_a_json_reply_that_is_not_an_object_is_a_failed_attempt() -> None:
    replies = [b"null", b"[]", json.dumps(_raw()).encode()]

    def runner(command: list[str], stdin: str, cwd: Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 0, replies.pop(0), b"")

    _, raw, problems, attempts = e6.ask(["cli"], "m", "model-x", runner, lambda s: None)
    assert raw is not None and problems == [] and attempts == 3


def test_answers_outside_the_sample_are_refused_when_scoring() -> None:
    units = [_unit("1", 21700, 21700)]
    messages = {"1": "m1", "9": "m9"}
    records = _records({"1": "ALLOTMENT: $217.00", "9": "ALLOTMENT: $1.00"}, messages)
    sample = {"method": "m", "seed": 1, "size": 1, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    meta = {"prompt_sha256": "p", "model_requested": "model-x"}
    with pytest.raises(ValueError, match="1 units outside the sample"):
        e6.evaluate(sample, units, records, meta, "p", {"1": "m1"})


def test_calls_per_unit_are_counted_from_the_records() -> None:
    units = [_unit("1", 21700, 21700), _unit("2", 2300, 2400)]
    messages = {"1": "m1", "2": "m2"}
    records = _records({"1": "ALLOTMENT: $217.00", "2": "ALLOTMENT: $23.00"}, messages)
    records["1"]["attempts"], records["2"]["attempts"] = 1, 2
    records["2"]["model_output_tokens"] = {"model-x": 10, "side": 3}
    sample = {"method": "m", "seed": 1, "size": 2, "frame_units": 9, "sample_sha256": "s",
              "data_sha256": "d"}  # fmt: skip
    meta = {"prompt_sha256": "p", "model_requested": "model-x"}
    report = e6.evaluate(sample, units, records, meta, "p", messages)
    assert report["calls_per_unit"] == {
        "model_id_sessions_per_unit_max": 2,
        "units_with_more_than_one_model_id_session": 1,
        "units_whose_session_also_called_another_model": 1,
        "only_model_id_called_once_per_unit": False,
    }
