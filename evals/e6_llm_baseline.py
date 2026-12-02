"""E6: how well does an LLM alone compute the monthly SNAP allotment the engine computes?

    python -m evals.e6_llm_baseline sample                       # write evals/e6/sample.json
    python -m evals.e6_llm_baseline run --cli CLI --model MODEL  # ask about each unanswered unit
    python -m evals.e6_llm_baseline score                        # write evals/results/e6.json

The sample is 200 units drawn with a published seed from the E1-compared population in the 48
contiguous States and DC. Each unit's household facts (the same ones E1 gives the engine) are
written into evals/e6/prompt.md and sent to the model in one call with no tools. Its final line
is parsed as dollars and cents and judged against USDA's FSBEN, and so is the engine's answer
on the same unit, computed here. `sample` and `score` never call a model.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import fcntl
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from recount_engine import Household, Options, Status, calculate

from evals import e1_qc_fidelity as e1

ROOT = Path(__file__).resolve().parents[1]
E6_DIR = ROOT / "evals" / "e6"
PROMPT = E6_DIR / "prompt.md"
SAMPLE = E6_DIR / "sample.json"
ANSWERS = E6_DIR / "answers.jsonl"
RUN = E6_DIR / "run.json"
RESPONSES = E6_DIR / "responses"
LOCK = E6_DIR / ".run.lock"
OUT = ROOT / "evals" / "results" / "e6.json"

SEED = 302024
SAMPLE_SIZE = 200
FRAME_AREA = "contiguous"
SAMPLE_METHOD = (
    "Simple random sample without replacement, not stratified: random.Random(seed).sample() "
    "over the HHLDNO values (sorted as integers) of every E1-compared unit in the 48 contiguous "
    "States and DC, i.e. units E1 neither excludes (MFIP, SSI-CAP standard benefit) nor reports "
    "INCONCLUSIVE, whose allotment area is 'contiguous'. Alaska, Hawaii, Guam and the Virgin "
    "Islands are outside the frame because the prompt states the 48-States area."
)

# Declared in evals/TARGETS.md before the first run.
ENGINE_EXACT_TARGET = 0.95
LLM_EXACT_EXPECTED_BELOW = 0.80
LLM_WITHIN5_EXPECTED_BELOW = 0.95

FINAL_LINE = re.compile(r"ALLOTMENT:\s*\$(?P<dollars>\d{1,3}(?:,\d{3})+|\d+)\.(?P<cents>\d{2})")
MAX_ATTEMPTS = 4
BACKOFF_SECONDS = (30, 90, 240)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- the prompt


def load_prompt(path: Path = PROMPT) -> tuple[str, str]:
    """(system prompt, user message template): the two ```text blocks of prompt.md, in order."""
    blocks = re.findall(r"^```text\n(.*?)\n```$", path.read_text(encoding="utf-8"), re.M | re.S)
    if len(blocks) != 2:
        raise ValueError(f"{path.name} must hold exactly two ```text blocks, found {len(blocks)}")
    return blocks[0], blocks[1]


def money(cents: int) -> str:
    """Integer cents as dollars and cents, e.g. 163700 -> '$1,637.00'."""
    if cents < 0:
        raise ValueError("money in the prompt is never negative")
    return f"${cents // 100:,}.{cents % 100:02d}"


def facts(household: Household, options: Options) -> dict[str, str]:
    """The engine's inputs for one unit, in plain words. Refuses a unit the prompt cannot state."""
    if household.fiscal_year != e1.FISCAL_YEAR or household.area != FRAME_AREA:
        raise ValueError("the prompt states FY2024 in the 48 contiguous States and DC only")
    if household.program != "regular" or household.utilities != "actual":
        raise ValueError("the prompt states regular rules with actual utility costs only")
    if household.initial_month or options != Options(child_support=options.child_support):
        raise ValueError("the prompt states the default rounding options and a full month only")
    if household.child_support_paid_cents and options.child_support != "deduction":
        raise ValueError("the prompt states child support paid as a deduction only")
    categorical = household.categorically_eligible
    return {
        "unit_size": str(household.unit_size),
        "elderly_or_disabled": str(household.elderly_or_disabled_members),
        "earned": money(household.earned_income_cents),
        "unearned": money(household.unearned_income_cents),
        "dependent_care": money(household.dependent_care_cents),
        "child_support": money(household.child_support_paid_cents),
        "medical": money(household.medical_expenses_cents),
        "shelter": money(household.shelter_costs_cents),
        "homeless": "yes" if household.homeless_shelter_deduction else "no",
        "assets": "not recorded"
        if household.assets_cents is None
        else money(household.assets_cents),
        "categorical": "not recorded" if categorical is None else ("yes" if categorical else "no"),
    }


def render(template: str, household: Household, options: Options) -> str:
    return template.format(**facts(household, options))


# ---------------------------------------------------------------- parsing the answer


def parse_answer(text: str | None) -> int | None:
    """The allotment in cents from the reply's last non-blank line, or None when that line is
    not 'ALLOTMENT: $<dollars>.<cents>'. Markdown emphasis or code marks around the line are
    ignored; anything else (a missing line, a range, words after it) makes it unparseable."""
    if not text:
        return None
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return None
    found = FINAL_LINE.fullmatch(lines[-1].strip("*_` \t"))
    if found is None:
        return None
    return int(found["dollars"].replace(",", "")) * 100 + int(found["cents"])


# ---------------------------------------------------------------- the sample


@dataclass(frozen=True)
class SampledUnit:
    unit_id: str
    household: Household
    options: Options
    fsben_cents: int
    engine_cents: int
    e1_outcome: str  # "exact" or the E1 mismatch cause


def frame(csv_path: Path = e1.CSV) -> dict[str, SampledUnit]:
    """Every E1-compared unit in the contiguous area, by HHLDNO, with the engine's answer."""
    c = e1.COLUMNS
    units: dict[str, SampledUnit] = {}
    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            unit = e1.to_unit(row, c)
            if unit.excluded or unit.inconclusive or unit.household is None:
                continue
            if unit.household.area != FRAME_AREA:
                continue
            result = calculate(unit.household, unit.options)
            if result.status == Status.INCONCLUSIVE:
                continue
            engine_cents = result.allotment_cents or 0
            fsben = e1.dollars(row, c["benefit"])
            outcome = "exact" if engine_cents == fsben else e1.cause(unit, result, c)
            unit_id = row[c["record_id"]].strip()
            units[unit_id] = SampledUnit(
                unit_id, unit.household, unit.options, fsben, engine_cents, outcome
            )
    return units


def draw(unit_ids: Iterable[str], seed: int = SEED, size: int = SAMPLE_SIZE) -> list[str]:
    """The sampled ids, sorted as integers. Deterministic for a given seed and id set."""
    ordered = sorted(unit_ids, key=int)
    return sorted(random.Random(seed).sample(ordered, size), key=int)


def sample_digest(units: Iterable[SampledUnit]) -> str:
    """SHA-256 of the sampled units' ids and engine inputs, as canonical JSON."""
    payload = [
        {"id": u.unit_id, "household": u.household.model_dump(), "options": u.options.model_dump()}
        for u in sorted(units, key=lambda u: int(u.unit_id))
    ]
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())


def build_sample(csv_path: Path = e1.CSV) -> dict[str, Any]:
    population = frame(csv_path)
    ids = draw(population)
    return {
        "eval": "E6",
        "seed": SEED,
        "size": SAMPLE_SIZE,
        "method": SAMPLE_METHOD,
        "data_sha256": sha256(csv_path.read_bytes()),
        "frame_units": len(population),
        "sample_sha256": sample_digest(population[i] for i in ids),
        "sample_sha256_covers": "ids, engine Household and Options of each sampled unit",
        "unit_ids": ids,
    }


def load_sample(
    path: Path = SAMPLE, csv_path: Path = e1.CSV
) -> tuple[dict[str, Any], list[SampledUnit]]:
    """The committed sample, redrawn from the data and checked against what was committed."""
    declared = json.loads(path.read_text(encoding="utf-8"))
    population = frame(csv_path)
    problems = []
    if sha256(csv_path.read_bytes()) != declared["data_sha256"]:
        problems.append("the QC file is not the one the sample was drawn from")
    ids = draw(population, declared["seed"], declared["size"])
    if ids != declared["unit_ids"]:
        problems.append("redrawing with the published seed does not give the committed unit ids")
    units = [population[i] for i in declared["unit_ids"] if i in population]
    if len(units) != len(declared["unit_ids"]):
        problems.append("some committed unit ids are not in the E1-compared frame")
    elif sample_digest(units) != declared["sample_sha256"]:
        problems.append("the sampled units' engine inputs changed since the sample was committed")
    if problems:
        raise ValueError("; ".join(problems))
    return declared, units


# ---------------------------------------------------------------- calling the model


def cli_command(cli: str, model: str, system: str) -> list[str]:
    """Print mode, no tools, no MCP servers, no saved session; the user message goes on stdin.
    `--safe-mode` turns off CLAUDE.md files and other customisations, and `--setting-sources ""`
    stops the user, project and local settings files (a per-model effort level, for one) from
    applying, so prompt.md and this command define the call."""
    return [
        cli, "-p", "--model", model, "--tools", "", "--safe-mode", "--strict-mcp-config",
        "--setting-sources", "", "--no-session-persistence", "--output-format", "json",
        "--system-prompt", system,
    ]  # fmt: skip


def response_problems(raw: Mapping[str, Any], model: str) -> list[str]:
    """Why a CLI JSON result is not a clean, tool-free answer from the requested model."""
    problems = []
    if raw.get("is_error") or raw.get("subtype") != "success":
        problems.append(
            f"CLI reported an error: {raw.get('subtype')} {raw.get('api_error_status')}"
        )
    if raw.get("num_turns") != 1:
        problems.append(f"{raw.get('num_turns')} turns, not 1 (a tool may have been used)")
    if raw.get("permission_denials"):
        problems.append("the CLI denied a tool request")
    result = raw.get("result")
    if not isinstance(result, str) or not result.strip():
        problems.append("no answer text in result")
    server_tools = (raw.get("usage") or {}).get("server_tool_use") or {}
    if any(server_tools.values()):
        problems.append(f"server tools used: {server_tools}")
    usage = raw.get("modelUsage") or {}
    if model not in usage or not usage[model].get("outputTokens"):
        problems.append(f"no output from {model} in modelUsage ({sorted(usage)})")
    elif answer_model(raw) != model:
        problems.append(f"the answer turn is not from {model} (it is {answer_model(raw)})")
    return problems


def answer_model(raw: Mapping[str, Any] | None) -> str | None:
    """The model that wrote the answer: the one model whose output tokens equal the answer
    turn's (`usage.output_tokens`). The CLI can also list side requests of its own in
    `modelUsage`; those are not the answer turn. None when no single model matches."""
    if not raw:
        return None
    turn = (raw.get("usage") or {}).get("output_tokens")
    usage = raw.get("modelUsage") or {}
    matches = [name for name, u in usage.items() if turn and u.get("outputTokens") == turn]
    return matches[0] if len(matches) == 1 else None


Runner = Callable[[list[str], str, Path], subprocess.CompletedProcess[bytes]]


def _subprocess_runner(
    command: list[str], stdin: str, cwd: Path
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(command, input=stdin.encode(), capture_output=True, cwd=cwd, timeout=900)


def ask(
    command: list[str],
    message: str,
    model: str,
    runner: Runner = _subprocess_runner,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[bytes | None, dict[str, Any] | None, list[str], int]:
    """(raw stdout, parsed JSON, problems, attempts). Retries with back-off on CLI errors,
    timeouts and rate limits; a clean answer stops at once."""
    problems: list[str] = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        with tempfile.TemporaryDirectory() as empty:
            try:
                done = runner(command, message, Path(empty))
            except subprocess.TimeoutExpired:
                problems = ["timed out"]
            else:
                try:
                    raw = json.loads(done.stdout)
                except json.JSONDecodeError:
                    err = done.stderr.decode(errors="replace").strip()[-300:]
                    problems = [f"exit {done.returncode}, no JSON on stdout: {err}"]
                else:
                    if not isinstance(raw, dict):
                        problems = [
                            f"the CLI printed JSON that is not an object: {type(raw).__name__}"
                        ]
                    else:
                        problems = response_problems(raw, model)
                    if not problems:
                        return done.stdout, raw, [], attempt
        if attempt < MAX_ATTEMPTS:
            sleep(BACKOFF_SECONDS[attempt - 1])
    return None, None, problems, MAX_ATTEMPTS


def cli_version(cli: str) -> str:
    done = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=60)
    return done.stdout.strip()


def read_answers(path: Path = ANSWERS) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    records = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line)
    return {r["id"]: r for r in records}


def write_answers(records: Mapping[str, Mapping[str, Any]], path: Path = ANSWERS) -> None:
    """Write the whole file to a temporary file and move it into place, so an interruption
    leaves either the old file or the new one, never a partial one."""
    lines = [json.dumps(records[k], sort_keys=True) for k in sorted(records, key=int)]
    partial = path.with_name(path.name + ".partial")
    partial.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    os.replace(partial, path)


@contextlib.contextmanager
def run_lock(path: Path | None = None) -> Iterator[None]:
    """One runner at a time: two runners would overwrite each other's answers."""
    lock_path = path or LOCK
    with lock_path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                f"another E6 run holds {lock_path.name}; wait for it to finish"
            ) from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def merge_retry(record: dict[str, Any], prior: Mapping[str, Any] | None) -> dict[str, Any]:
    """A unit asked again keeps the count and errors of its earlier, failed attempts."""
    if not prior:
        return record
    return {
        **record,
        "attempts": record["attempts"] + int(prior.get("attempts") or 0),
        "earlier_problems": [*prior.get("earlier_problems", []), *prior.get("problems", [])],
    }


def answer_record(
    unit_id: str, message: str, raw_bytes: bytes | None, raw: Mapping[str, Any] | None,
    problems: list[str], attempts: int,
) -> dict[str, Any]:  # fmt: skip
    """What is committed per unit: enough to re-parse and re-score without calling again."""
    usage = (raw or {}).get("modelUsage") or {}
    return {
        "id": unit_id,
        "message_sha256": sha256(message.encode()),
        "response_sha256": sha256(raw_bytes) if raw_bytes is not None else None,
        "answer_text": (raw or {}).get("result"),
        "num_turns": (raw or {}).get("num_turns"),
        "answer_model": answer_model(raw),
        "model_output_tokens": {m: u.get("outputTokens") for m, u in sorted(usage.items())},
        "model_input_tokens": {m: input_tokens(u) for m, u in sorted(usage.items())},
        "attempts": attempts,
        "problems": problems,
    }


def input_tokens(usage: Mapping[str, Any]) -> int:
    """All input tokens one model received in a session, cached or not."""
    keys = ("inputTokens", "cacheCreationInputTokens", "cacheReadInputTokens")
    return sum(int(usage.get(k) or 0) for k in keys)


def answered(record: Mapping[str, Any]) -> bool:
    """A unit counts as answered only with both a recorded response and answer text."""
    return bool(record.get("response_sha256")) and bool(record.get("answer_text"))


def refuse_another_prompt(
    records: Mapping[str, Mapping[str, Any]],
    meta: Mapping[str, Any],
    prompt_sha256: str,
    messages: Mapping[str, str],
) -> None:
    """A resumed run may only add answers asked with the prompt and messages already used."""
    if meta.get("prompt_sha256", prompt_sha256) != prompt_sha256:
        raise ValueError(
            f"run.json records prompt.md {meta['prompt_sha256']}, not {prompt_sha256}: move "
            "answers.jsonl and run.json aside before running another prompt"
        )
    stale = [
        k
        for k, r in records.items()
        if k in messages and r.get("message_sha256") != sha256(messages[k].encode())
    ]
    if stale:
        raise ValueError(
            f"{len(stale)} answers were asked with a different message: move answers.jsonl "
            "and run.json aside before running another prompt"
        )


def refuse_another_command(
    records: Mapping[str, Mapping[str, Any]], meta: Mapping[str, Any], command: list[str]
) -> None:
    """A resumed run may only add answers asked with the command already recorded, so
    run.json's command describes every answer in answers.jsonl."""
    if any(answered(r) for r in records.values()) and meta.get("command", command) != command:
        raise ValueError(
            "run.json records answers made with another command: move answers.jsonl and "
            "run.json aside before running with this one"
        )


def refuse_another_model(
    records: Mapping[str, Mapping[str, Any]], meta: Mapping[str, Any], model: str
) -> None:
    """A resumed run may only add answers from the model that wrote the existing ones."""
    others = {r.get("answer_model") for r in records.values() if r.get("response_sha256")}
    if others - {model}:
        raise ValueError(
            f"answers.jsonl holds answers from {sorted(map(str, others))}, not {model}: move "
            "answers.jsonl and run.json aside before running another model"
        )
    if meta.get("model_requested", model) != model:
        raise ValueError(
            f"run.json records a run of {meta['model_requested']}, not {model}: move "
            "answers.jsonl and run.json aside before running another model"
        )


def run(cli: str, model: str, concurrency: int = 2, csv_path: Path = e1.CSV) -> int:
    if not 1 <= concurrency <= 4:
        raise ValueError("concurrency must be 1 to 4")
    E6_DIR.mkdir(parents=True, exist_ok=True)
    with run_lock():
        return _run(cli, model, concurrency, csv_path)


def _run(cli: str, model: str, concurrency: int, csv_path: Path) -> int:
    _, units = load_sample(SAMPLE, csv_path)
    system, template = load_prompt()
    command = cli_command(cli, model, system)
    messages = {u.unit_id: render(template, u.household, u.options) for u in units}
    records = read_answers()
    meta = json.loads(RUN.read_text("utf-8")) if RUN.exists() else {}
    refuse_another_model(records, meta, model)
    refuse_another_prompt(records, meta, sha256(PROMPT.read_bytes()), messages)
    todo = [u for u in units if not answered(records.get(u.unit_id, {}))]
    if not todo:
        print(f"all {len(units)} units are answered; run.json is unchanged")
        return 0
    recorded_command = [*command[:-1], "<system prompt from prompt.md>"]
    refuse_another_command(records, meta, recorded_command)
    RESPONSES.mkdir(parents=True, exist_ok=True)
    meta.update(
        {
            "cli_version": cli_version(cli),
            "model_requested": model,
            "command": recorded_command,
            "prompt_sha256": sha256(PROMPT.read_bytes()),
            "concurrency": concurrency,
        }
    )
    meta.setdefault("started_utc", datetime.now(UTC).isoformat(timespec="seconds"))
    meta.pop("finished_utc", None)
    # Recorded before the first call, so an interrupted run's answers are still tied to it.
    RUN.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    def one(unit: SampledUnit) -> dict[str, Any]:
        message = messages[unit.unit_id]
        raw_bytes, raw, problems, attempts = ask(command, message, model)
        if raw_bytes is not None:
            (RESPONSES / f"{unit.unit_id}.json").write_bytes(raw_bytes)
        return answer_record(unit.unit_id, message, raw_bytes, raw, problems, attempts)

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for done, record in enumerate(pool.map(one, todo), start=1):
            records[record["id"]] = merge_retry(record, records.get(record["id"]))
            write_answers(records)
            status = "ok" if not record["problems"] else "; ".join(record["problems"])
            print(f"[{done}/{len(todo)}] unit {record['id']}: {status}", flush=True)
    meta["finished_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    RUN.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    failed = [k for k, r in records.items() if not answered(r)]
    print(f"{len(records) - len(failed)} answered, {len(failed)} without an answer")
    return 1 if failed else 0


# ---------------------------------------------------------------- scoring


def rate(part: int, whole: int) -> float:
    return round(part / whole, 6) if whole else 0.0


def mean_cents(values: list[int]) -> int | None:
    """Mean of integer cents, rounded half away from zero to a whole cent; None when empty."""
    if not values:
        return None
    total, n = sum(values), len(values)
    magnitude = (2 * abs(total) + n) // (2 * n)
    return magnitude if total >= 0 else -magnitude


def metrics(answers: Mapping[str, int | None], truth: Mapping[str, int]) -> dict[str, Any]:
    """How one answerer did against FSBEN. An unparseable answer counts as wrong in every rate;
    the error statistics are over parsed answers only."""
    units = len(truth)
    parsed = {k: answers[k] for k in truth if answers.get(k) is not None}
    errors = [v - truth[k] for k, v in parsed.items() if v is not None]
    exact = sum(1 for e in errors if e == 0)
    within5 = sum(1 for e in errors if abs(e) <= 500)
    return {
        "units": units,
        "parsed": len(parsed),
        "unparseable": units - len(parsed),
        "exact_matches": exact,
        "exact_match_rate": rate(exact, units),
        "within_5_dollars": within5,
        "within_5_dollars_rate": rate(within5, units),
        "mean_absolute_error_cents": mean_cents([abs(e) for e in errors]),
        "mean_signed_error_cents": mean_cents(errors),
        "max_absolute_error_cents": max((abs(e) for e in errors), default=None),
        "below_fsben": sum(1 for e in errors if e < 0),
        "above_fsben": sum(1 for e in errors if e > 0),
        "error_stats_over": "parsed answers only",
    }


def harm(llm: Mapping[str, int | None], engine: Mapping[str, int]) -> dict[str, Any]:
    """Direction of the LLM's answer relative to the engine's on each unit."""
    direction: Counter[str] = Counter()
    for unit_id, engine_cents in engine.items():
        answer = llm.get(unit_id)
        if answer is None:
            direction["unparseable"] += 1
        elif answer < engine_cents:
            direction["less"] += 1
        elif answer > engine_cents:
            direction["more"] += 1
        else:
            direction["same"] += 1
    return {
        "llm_pays_less_than_engine": direction["less"],
        "llm_pays_less_than_engine_rate": rate(direction["less"], len(engine)),
        "llm_pays_more_than_engine": direction["more"],
        "llm_equals_engine": direction["same"],
        "llm_unparseable": direction["unparseable"],
    }


def misses(units: list[SampledUnit], llm: Mapping[str, int | None]) -> dict[str, Any]:
    """Every unit the LLM did not match to the cent, with the size of each miss."""
    wrong = [u for u in units if llm.get(u.unit_id) != u.fsben_cents]
    sizes: Counter[str] = Counter()
    nothing = spurious = 0
    for unit in wrong:
        answer = llm.get(unit.unit_id)
        if answer is None:
            sizes["unparseable"] += 1
            continue
        gap = abs(answer - unit.fsben_cents)
        sizes["$1 or less" if gap <= 100 else "over $1 to $5" if gap <= 500 else "over $5"] += 1
        nothing += answer == 0 and unit.fsben_cents > 0
        spurious += answer > 0 and unit.fsben_cents == 0
    return {
        "units": len(wrong),
        "by_size": {k: sizes[k] for k in ("$1 or less", "over $1 to $5", "over $5", "unparseable")},
        "llm_pays_nothing_where_fsben_pays": nothing,
        "llm_pays_where_fsben_pays_nothing": spurious,
        "rows": [
            {
                "id": u.unit_id,
                "llm_cents": llm.get(u.unit_id),
                "fsben_cents": u.fsben_cents,
                "engine_cents": u.engine_cents,
                "e1_outcome": u.e1_outcome,
            }
            for u in wrong
        ],
    }


def by_e1_outcome(units: list[SampledUnit], llm: Mapping[str, int | None]) -> dict[str, Any]:
    groups: dict[str, list[SampledUnit]] = {}
    for unit in units:
        groups.setdefault(unit.e1_outcome, []).append(unit)
    return {
        outcome: {
            "units": len(group),
            "engine_exact": sum(1 for u in group if u.engine_cents == u.fsben_cents),
            "llm_exact": sum(1 for u in group if llm.get(u.unit_id) == u.fsben_cents),
        }
        for outcome, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    }


def headline(
    llm: Mapping[str, Any], engine: Mapping[str, Any], direction: Mapping[str, Any], model: str
) -> list[dict[str, Any]]:
    gap = round(engine["exact_match_rate"] - llm["exact_match_rate"], 6)
    return [
        {
            "label": "LLM exact-cent match with FSBEN",
            "value": llm["exact_match_rate"],
            "unit": "rate",
            "target": f"below {LLM_EXACT_EXPECTED_BELOW} (declared expectation)",
            "met": llm["exact_match_rate"] < LLM_EXACT_EXPECTED_BELOW,
        },
        {
            "label": "Engine exact-cent match with FSBEN, same units",
            "value": engine["exact_match_rate"],
            "unit": "rate",
            "target": f"at least {ENGINE_EXACT_TARGET}",
            "met": engine["exact_match_rate"] >= ENGINE_EXACT_TARGET,
        },
        {
            "label": "Engine exact-match rate minus LLM exact-match rate",
            "value": gap,
            "unit": "rate",
            "target": "above 0",
            "met": gap > 0,
        },
        {
            "label": "LLM within $5 of FSBEN",
            "value": llm["within_5_dollars_rate"],
            "unit": "rate",
            "target": f"below {LLM_WITHIN5_EXPECTED_BELOW} (declared expectation)",
            "met": llm["within_5_dollars_rate"] < LLM_WITHIN5_EXPECTED_BELOW,
        },
        {
            "label": "Engine within $5 of FSBEN",
            "value": engine["within_5_dollars_rate"],
            "unit": "rate",
        },
        {
            "label": "LLM mean absolute error (parsed answers)",
            "value": llm["mean_absolute_error_cents"],
            "unit": "cents",
        },
        {
            "label": "Engine mean absolute error",
            "value": engine["mean_absolute_error_cents"],
            "unit": "cents",
        },
        {
            "label": "LLM answers that could not be parsed",
            "value": llm["unparseable"],
            "unit": "count",
        },
        {
            "label": "Units where the LLM would pay less than the engine",
            "value": direction["llm_pays_less_than_engine"],
            "unit": "count",
        },
        {"label": "Units sampled", "value": llm["units"], "unit": "count"},
        {"label": "Model id", "value": model, "unit": "text"},
    ]


def evaluate(
    sample: Mapping[str, Any],
    units: list[SampledUnit],
    records: Mapping[str, Mapping[str, Any]],
    meta: Mapping[str, Any],
    prompt_sha256: str,
    messages: Mapping[str, str],
) -> dict[str, Any]:
    """The E6 report from the committed answers. Never calls a model."""
    problems = []
    if meta.get("prompt_sha256") != prompt_sha256:
        problems.append("the answers were produced with a different prompt.md")
    stale = [
        u.unit_id
        for u in units
        if u.unit_id in records
        and records[u.unit_id]["message_sha256"] != sha256(messages[u.unit_id].encode())
    ]
    if stale:
        problems.append(f"{len(stale)} answers were asked with a different message")
    extra = set(records) - {u.unit_id for u in units}
    if extra:
        problems.append(f"answers.jsonl holds {len(extra)} units outside the sample")
    answered_records = [r for r in records.values() if r.get("response_sha256")]
    foreign = [
        r["id"] for r in answered_records if r.get("answer_model") != meta.get("model_requested")
    ]
    if foreign:
        problems.append(f"{len(foreign)} answers were not written by {meta.get('model_requested')}")
    if problems:
        raise ValueError("; ".join(problems))
    truth = {u.unit_id: u.fsben_cents for u in units}
    engine = {u.unit_id: u.engine_cents for u in units}
    llm = {u.unit_id: parse_answer(records.get(u.unit_id, {}).get("answer_text")) for u in units}
    no_response = [u.unit_id for u in units if not answered(records.get(u.unit_id, {}))]
    llm_metrics = metrics(llm, truth)
    llm_metrics["no_response"] = len(no_response)
    engine_metrics = metrics(engine, truth)
    direction = harm(llm, engine)
    model = str(meta.get("model_requested"))
    sessions: Counter[str] = Counter()
    tokens: Counter[str] = Counter()
    for record in records.values():
        for name, n in record.get("model_output_tokens", {}).items():
            if n:
                sessions[name] += 1
                tokens[name] += n
    answer_inputs = [
        r["model_input_tokens"][r["answer_model"]]
        for r in answered_records
        if r.get("answer_model") in (r.get("model_input_tokens") or {})
    ]
    sides = side_requests(answered_records)
    sessions_per_unit = [int(r.get("attempts") or 1) for r in answered_records]
    also_other = sum(
        1
        for r in answered_records
        if set(r.get("model_output_tokens") or {}) - {r.get("answer_model")}
    )
    calls_per_unit = {
        "model_id_sessions_per_unit_max": max(sessions_per_unit, default=0),
        "units_with_more_than_one_model_id_session": sum(1 for n in sessions_per_unit if n > 1),
        "units_whose_session_also_called_another_model": also_other,
        "only_model_id_called_once_per_unit": (
            max(sessions_per_unit, default=0) <= 1 and also_other == 0
        ),
    }
    return {
        "eval": "E6",
        "question": (
            "How well does an LLM alone, with no tools, compute the monthly SNAP allotment from "
            "the household facts the engine receives, compared with the engine, both judged "
            "against USDA's calculated benefit FSBEN?"
        ),
        "status": "INCOMPLETE" if no_response else "COMPLETE",
        "incomplete_units": no_response,
        "call_errors": dict(
            Counter(p for r in records.values() for p in r.get("problems", [])).most_common()
        ),
        "sample": {
            "method": sample["method"],
            "seed": sample["seed"],
            "size": sample["size"],
            "frame_units": sample["frame_units"],
            "sample_sha256": sample["sample_sha256"],
            "data_sha256": sample["data_sha256"],
            "unit_ids_file": "evals/e6/sample.json",
            "e1_outcomes_in_sample": {k: v["units"] for k, v in by_e1_outcome(units, llm).items()},
        },
        "prompt": {"file": "evals/e6/prompt.md", "sha256": prompt_sha256},
        "model_id": model,
        "answers_by_model": dict(
            Counter(str(r.get("answer_model")) for r in records.values()).most_common()
        ),
        "output_tokens_note": (
            "answers_by_model counts, per answer, the model whose output tokens equal the "
            "answer turn's; the runner rejects any answer not written by model_id. "
            "output_tokens_by_model also lists side requests the CLI makes on its own in each "
            "session; they are not the answer turn."
        ),
        "output_tokens_by_model": {
            name: {"calls": sessions[name], "output_tokens": tokens[name]}
            for name, _ in tokens.most_common()
        },
        "answer_request_input_tokens": (
            {"min": min(answer_inputs), "max": max(answer_inputs)} if answer_inputs else None
        ),
        "side_requests_note": (
            "side_requests lists, per model other than the one that wrote the answer, the "
            "requests the CLI sent on its own in the same session as the answer request. They "
            "are not the answer turn and nothing they return is scored. The CLI's JSON output "
            "gives only their token counts, not their content; a side request whose input is "
            "larger than the answer request's in every session most likely carried the unit's "
            "message, and so its household facts, to that model too."
        ),
        "side_requests": sides,
        "calls_per_unit_note": (
            "Each attempt is one CLI session with one answer turn from model_id "
            "(num_turns 1); a unit's sessions are its recorded attempts. "
            "only_model_id_called_once_per_unit is true only when every answered unit had one "
            "session and no session called any other model."
        ),
        "calls_per_unit": calls_per_unit,
        "run_caveats": run_caveats(meta, sides),
        "cli_version": meta.get("cli_version"),
        "command": meta.get("command"),
        "run_started_utc": meta.get("started_utc"),
        "run_finished_utc": meta.get("finished_utc"),
        "answers_file": "evals/e6/answers.jsonl",
        "scoring": (
            "Exact means the answer equals FSBEN to the cent. An answer whose last line is not "
            "'ALLOTMENT: $<dollars>.<cents>' is unparseable and counts as wrong in every rate."
        ),
        "llm": llm_metrics,
        "engine": engine_metrics,
        "llm_vs_engine": direction,
        "llm_misses": misses(units, llm),
        "by_e1_outcome": by_e1_outcome(units, llm),
        "headline": headline(llm_metrics, engine_metrics, direction, model),
    }


def side_requests(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Per model other than each session's answer model: sessions, tokens, and how its input
    compares with the answer request's input in the same session."""
    found: dict[str, dict[str, Any]] = {}
    for record in records:
        outputs = record.get("model_output_tokens") or {}
        inputs = record.get("model_input_tokens") or {}
        answer_in = inputs.get(record.get("answer_model"))
        for name in sorted(set(outputs) | set(inputs)):
            if name == record.get("answer_model"):
                continue
            side = found.setdefault(
                name, {"sessions": 0, "input_tokens": 0, "output_tokens": 0, "more": []}
            )
            side["sessions"] += 1
            side["input_tokens"] += inputs.get(name) or 0
            side["output_tokens"] += outputs.get(name) or 0
            if answer_in is not None and inputs.get(name) is not None:
                side["more"].append(inputs[name] - answer_in)
    report = {}
    for name, side in sorted(found.items()):
        more = side.pop("more")
        report[name] = {
            **side,
            "input_tokens_more_than_answer_request": (
                {"min": min(more), "max": max(more)} if more else None
            ),
            "input_larger_than_answer_request_in_every_session": (
                len(more) == side["sessions"] and all(m > 0 for m in more)
            ),
        }
    return report


def run_caveats(meta: Mapping[str, Any], sides: Mapping[str, Any]) -> list[str]:
    """What the recorded run leaves open about how the model was called."""
    caveats = []
    command = meta.get("command")
    if not command:
        caveats.append(
            "run.json records no command, so how the model was called cannot be checked."
        )
    elif "--setting-sources" not in command:
        caveats.append(
            "The recorded command does not pass --setting-sources, so the user-level settings "
            "file of the machine that ran it could apply to each call (--safe-mode turns off "
            "CLAUDE.md files and other customisations, not settings such as a per-model effort "
            "level). The CLI output does not record the effort level used."
        )
    for name, side in sides.items():
        caveat = (
            f"{side['sessions']} answered sessions also sent a request of the CLI's own to "
            f"{name} (see side_requests); nothing it returned is scored."
        )
        more = side["input_tokens_more_than_answer_request"]
        if side["input_larger_than_answer_request_in_every_session"] and more:
            caveat += (
                f" Its input was {more['min']} to {more['max']} tokens larger than the answer "
                "request's in every session, so it most likely received the household facts too."
            )
        caveats.append(caveat)
    return caveats


def score(csv_path: Path = e1.CSV, out: Path = OUT) -> dict[str, Any]:
    sample, units = load_sample(SAMPLE, csv_path)
    _, template = load_prompt()
    messages = {u.unit_id: render(template, u.household, u.options) for u in units}
    if not RUN.exists():
        report: dict[str, Any] = {
            "eval": "E6",
            "status": "INCOMPLETE",
            "error": "no model run recorded (evals/e6/run.json is missing)",
        }
    else:
        meta = json.loads(RUN.read_text(encoding="utf-8"))
        report = evaluate(
            sample, units, read_answers(), meta, sha256(PROMPT.read_bytes()), messages
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("sample", "run", "score"))
    parser.add_argument("--csv", type=Path, default=e1.CSV)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--cli", help="the model CLI to call (run only)")
    parser.add_argument("--model", help="the model id to request (run only)")
    parser.add_argument("--concurrency", type=int, default=2)
    args = parser.parse_args(argv)
    if not args.csv.exists():
        print(f"{args.csv} not found: run make qc-download", file=sys.stderr)
        return 2
    if args.command == "sample":
        SAMPLE.write_text(json.dumps(build_sample(args.csv), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {SAMPLE}")
        return 0
    if args.command == "run":
        if not args.cli or not args.model:
            parser.error("run needs --cli and --model")
        return run(args.cli, args.model, args.concurrency, args.csv)
    report = score(args.csv, args.out)
    print(json.dumps(report.get("headline", report), indent=2))
    return 0 if report.get("status") == "COMPLETE" else 1


if __name__ == "__main__":
    sys.exit(main())
