"""The lookback: envelope, window, classification, history determinism, bisect, no adverse tools."""

from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from lookback import engine_at
from lookback.envelope import OutsideEnvelope, Remedy, check, discovery_window
from lookback.history import generate, history_hash
from lookback.run import bisect, classify

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"
WINDOW = discovery_window("2024-10")


def _remedy(**changes: Any) -> Remedy:
    base: dict[str, Any] = dict(
        record_id="U/2024-03", unit_id="U", month="2024-03", issued_cents=21600,
        correct_cents=21700, reference_cents=21700, remedy_cents=100, issuance_ledger_seq=7,
    )  # fmt: skip
    return Remedy(**{**base, **changes})


def test_a_remedy_inside_the_envelope_passes() -> None:
    assert check(_remedy(), WINDOW).remedy_cents == 100


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"remedy_cents": -100, "correct_cents": 21500}, "positive"),
        ({"remedy_cents": 0, "correct_cents": 21600}, "positive"),
        ({"month": "2023-09", "record_id": "U/2023-09"}, "outside the window"),
        ({"reference_cents": 21650}, "exceeds the reference"),
        ({"remedy_cents": 200}, "exceeds the reference"),
    ],
)
def test_the_envelope_refuses(changes: dict[str, Any], why: str) -> None:
    with pytest.raises(OutsideEnvelope, match=why):
        check(_remedy(**changes), WINDOW)


def test_discovery_window_is_the_anchor_month_and_the_12_before() -> None:
    assert len(WINDOW) == 13
    assert min(WINDOW) == "2023-10" and max(WINDOW) == "2024-10"
    assert "2023-09" not in WINDOW and "2024-11" not in WINDOW
    assert discovery_window("2025-01") >= {"2024-01", "2024-12", "2025-01"}


@pytest.mark.parametrize(
    ("issued", "fixed", "reference", "verdict"),
    [
        (21600, ("ELIGIBLE", 21700), ("ELIGIBLE", 21700), "UNDERPAID"),
        (21800, ("ELIGIBLE", 21700), ("ELIGIBLE", 21700), "OVERPAID"),
        (21700, ("ELIGIBLE", 21700), ("ELIGIBLE", 21700), "UNCHANGED"),
        (21600, ("ELIGIBLE", 21700), ("ELIGIBLE", 21800), "DISAGREE"),
        (21600, ("INCONCLUSIVE", None), ("ELIGIBLE", 21700), "INCONCLUSIVE"),
        (0, ("ELIGIBLE", 2300), ("INELIGIBLE", 0), "DISAGREE"),
    ],
)
def test_classification(
    issued: int, fixed: tuple[str, int | None], reference: tuple[str, int | None], verdict: str
) -> None:
    def outcome(pair: tuple[str, int | None]) -> dict[str, Any]:
        return {"status": pair[0], "allotment_cents": pair[1]}

    assert classify(issued, outcome(fixed), outcome(reference)) == verdict


@pytest.mark.skipif(not RAW.exists(), reason="needs make qc-download")
def test_history_is_determined_by_its_seed() -> None:
    a = history_hash(generate(1, limit=50))
    assert a == history_hash(generate(1, limit=50))
    assert a != history_hash(generate(2, limit=50))
    months = {d.month for d in generate(1, limit=1)}
    assert len(months) == 12 and min(months) == "2023-10" and max(months) == "2024-09"


def test_bisect_returns_the_first_release_with_the_wrong_amount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    amounts = {"r1": None, "r2": 21600, "r3": 21700}

    def fake_run(ref: str, records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {records[0]["id"]: {"status": "ELIGIBLE", "allotment_cents": amounts[ref]}}

    monkeypatch.setattr(engine_at, "run", fake_run)
    assert bisect(["r1", "r2", "r3"], {}, 21600) == "r2"
    assert bisect(["r1", "r3"], {}, 21600) is None


ADVERSE = re.compile(
    r"(reduce|lower|cut|decrease|terminate|close|suspend|claim|debt|recoup|recover|offset|deny)"
    r"_?(benefit|allotment|case|household)?",
    re.IGNORECASE,
)
ALLOWED = {"closed"}  # an appeal state name, not an action


def test_no_function_can_reduce_a_benefit_create_a_debt_or_close_a_case() -> None:
    """AGENTS.md rule 6: no code path for adverse actions in lookback/, api/ or factory/."""
    found = []
    for folder in ("lookback", "api", "factory"):
        for path in (ROOT / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                    continue
                if ADVERSE.search(node.name) and node.name not in ALLOWED:
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno} {node.name}")
    assert found == []


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="needs the git history and tags")
def test_the_tagged_releases_issue_the_appealed_amounts() -> None:
    household = {
        "fiscal_year": 2024, "unit_size": 1, "elderly_or_disabled_members": 1,
        "unearned_income_cents": 163700, "shelter_costs_cents": 191200, "assets_cents": 0,
        "categorically_eligible": True,
    }  # fmt: skip
    record = [{"id": "a", "household": household}]
    try:
        before = engine_at.run("engine-v0.1.0", record)["a"]
        after = engine_at.run("engine-v0.2.0", record)["a"]
    except Exception as exc:
        pytest.skip(f"releases not available: {exc}")
    assert (before["allotment_cents"], after["allotment_cents"]) == (21600, 21700)


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="needs the git history and tags")
def test_a_release_older_than_a_household_fact_runs_without_it() -> None:
    """T-013: a household that states verified shelter costs (7 CFR 273.9(d)(6)(i)) still runs
    on a release that predates the fact; the release gives what it issued then and says so."""
    household = {
        "fiscal_year": 2027, "unit_size": 1, "earned_income_cents": 80000,
        "shelter_costs_cents": 60000, "homeless_shelter_deduction": True, "assets_cents": 0,
    }  # fmt: skip
    try:
        engine_at.extract("engine-v0.2.0")
    except Exception as exc:
        pytest.skip(f"releases not available: {exc}")
    records = [
        {"id": "unstated", "household": household},
        {"id": "verified", "household": {**household, "shelter_costs_verified": True}},
    ]
    old = engine_at.run("engine-v0.2.0", records)  # a rejected field would raise here
    assert old["verified"]["allotment_cents"] == old["unstated"]["allotment_cents"] == 24000
    assert old["verified"]["ignored_fields"] == ["shelter_costs_verified"]
    assert "ignored_fields" not in old["unstated"]


def test_the_appellant_is_replayed_for_every_issued_month() -> None:
    from lookback.run import appellant_records, load_appeal

    appeal = load_appeal("A-001")
    records = appellant_records(appeal)
    assert [r.month for r in records] == appeal["issued_months"]
    assert {r.unit_id for r in records} == {"A-001"}
    assert all(r.household == appeal["household"] for r in records)


def test_a_failed_run_keeps_the_previous_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback import run as run_module

    previous = tmp_path / "A-001"
    previous.mkdir()
    old = '{"stage": "preview", "note": "old"}'
    (previous / "lookback.json").write_text(old, encoding="utf-8")

    def failing(args: Any, appeal: Any, out: Path) -> int:
        (out / "lookback.json").write_text("partial", encoding="utf-8")
        return 1

    monkeypatch.setattr(run_module, "_run", failing)
    argv = ["--appeal", "A-001", "--seed", "1", "--as-of", "2024-10-15",
            "--releases", "r1", "--fixed", "r1", "--out", str(tmp_path), "--preview"]  # fmt: skip
    assert run_module.main(argv) == 1
    assert (previous / "lookback.json").read_text(encoding="utf-8") == old
    left = sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(".lock"))
    assert left == ["A-001"]  # no staging left behind


def test_a_successful_run_replaces_the_previous_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback import run as run_module

    (tmp_path / "A-001").mkdir()
    (tmp_path / "A-001" / "stale.txt").write_text("old", encoding="utf-8")
    (tmp_path / "A-001" / "lookback.json").write_text('{"stage": "preview"}', encoding="utf-8")

    def succeeding(args: Any, appeal: Any, out: Path) -> int:
        (out / "lookback.json").write_text("new", encoding="utf-8")
        return 0

    monkeypatch.setattr(run_module, "_run", succeeding)
    argv = ["--appeal", "A-001", "--seed", "1", "--as-of", "2024-10-15",
            "--releases", "r1", "--fixed", "r1", "--out", str(tmp_path), "--preview"]  # fmt: skip
    assert run_module.main(argv) == 0
    assert sorted(p.name for p in (tmp_path / "A-001").iterdir()) == ["lookback.json"]
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(".lock")) == ["A-001"]


def test_a_failed_swap_puts_the_previous_run_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback import run as run_module

    final = tmp_path / "A-001"
    final.mkdir()
    (final / "lookback.json").write_text("old", encoding="utf-8")
    staged = tmp_path / ".A-001.stage"
    staged.mkdir()
    real_rename = Path.rename

    def rename(self: Path, target: Any) -> Any:
        if self == staged:
            raise OSError("disk full")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(run_module, "_exchange", lambda a, b: False)  # the two-rename fallback
    with pytest.raises(OSError):
        run_module._publish(staged, final)
    assert (final / "lookback.json").read_text(encoding="utf-8") == "old"


def test_an_interrupted_swap_is_recovered_by_the_next_publish(tmp_path: Path) -> None:
    from lookback import run as run_module

    previous = tmp_path / "A-001.previous"
    previous.mkdir()
    (previous / "lookback.json").write_text("old", encoding="utf-8")
    staged = tmp_path / ".A-001.stage"
    staged.mkdir()
    (staged / "lookback.json").write_text("new", encoding="utf-8")
    run_module._publish(staged, tmp_path / "A-001")
    assert (tmp_path / "A-001" / "lookback.json").read_text(encoding="utf-8") == "new"
    assert not previous.exists()


def test_publishing_exchanges_the_folders_in_one_step(tmp_path: Path) -> None:
    from lookback import run as run_module

    final = tmp_path / "A-001"
    final.mkdir()
    (final / "lookback.json").write_text("old", encoding="utf-8")
    staged = tmp_path / ".A-001.stage"
    staged.mkdir()
    (staged / "lookback.json").write_text("new", encoding="utf-8")
    if not run_module._exchange(staged, final):
        pytest.skip("renameat2 RENAME_EXCHANGE is not available here")
    assert (final / "lookback.json").read_text(encoding="utf-8") == "new"
    assert (staged / "lookback.json").read_text(encoding="utf-8") == "old"


def test_the_restoration_limit_is_cited_not_a_constant() -> None:
    from lookback.envelope import restoration_months

    assert restoration_months() == 12


@pytest.mark.parametrize(
    ("anchor", "rule", "month", "date", "admitted"),
    [
        ("2024-10-15", "REG-273.17-b", "2023-10", "2023-10-01", True),  # 12 months before
        ("2024-10-15", "REG-273.17-b", "2023-09", "2023-09-30", False),
        ("2024-08-01", "REG-273.17-a-1", "2023-08", "2023-08-01", True),  # exactly 12 months
        ("2024-08-01", "REG-273.17-a-1", "2023-07", "2023-07-31", False),
        ("2024-08-15", "REG-273.17-a-1", "2023-08", "2023-08-01", False),  # date, not month
        ("2024-03-31", "REG-273.17-a-1", "2023-03", "2023-03-31", True),
    ],
)
def test_windows_follow_the_rule_their_anchor_comes_from(
    anchor: str, rule: str, month: str, date: str, admitted: bool
) -> None:
    from lookback.envelope import Window

    assert Window(anchor, rule, 12).admits(month, date) is admitted


def test_the_appellant_window_uses_the_earliest_anchor() -> None:
    from lookback.run import appellant_window

    def window(appeal: dict[str, Any]) -> dict[str, object]:
        found = appellant_window(appeal, "2024-10-15", 12)
        assert found is not None
        return found.describe()

    assert window({"fair_hearing_requested": "2024-08-01"}) == {
        "anchor_date": "2024-08-01", "rule": "REG-273.17-a-1", "months": 12,
    }  # fmt: skip
    assert window({})["rule"] == "REG-273.17-b"
    both = {"fair_hearing_requested": "2024-08-01", "restoration_requested": "2024-06-02"}
    assert window(both)["anchor_date"] == "2024-06-02"
    assert appellant_window({"judicial_action": True}, "2024-10-15", 12) is None


def test_a_sample_run_writes_disagreements_and_hashes_its_review_files(tmp_path: Path) -> None:
    import hashlib
    import json

    from lookback.ledger import verify
    from lookback.run import main

    if not RAW.exists() or not (ROOT / ".git").exists():
        pytest.skip("needs the QC data and the git tags")
    argv = ["--appeal", "A-001", "--seed", "20240930", "--as-of", "2024-10-15",
            "--releases", "engine-v0.0.1", "engine-v0.1.0", "engine-v0.2.0",
            "--fixed", "engine-v0.2.0", "--limit", "30", "--out", str(tmp_path),
            "--preview"]  # fmt: skip
    try:
        code = main(argv)
    except Exception as exc:  # releases not available in this checkout
        pytest.skip(f"releases not available: {exc}")
    assert code == 0
    run = tmp_path / "A-001"
    summary = json.loads((run / "lookback.json").read_text("utf-8"))
    for name, digest in summary["review_files_sha256"].items():
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == digest
    assert summary["windows"]["appellant"]["rule"] == "REG-273.17-a-1"
    assert summary["appellant"]["remedy_rows"] == 7
    assert verify(run / "ledger.jsonl") is None
    # A preview proposes nothing, and its ledger says so for every row.
    actions = Counter(json.loads(line)["action"] for line in (run / "ledger.jsonl").open("rb"))
    assert actions["remedy-preview"] == summary["remedy_rows"] and actions["remedy-proposed"] == 0


def test_a_dir_ref_must_hold_an_engine_tree(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no engine tree"):
        engine_at.engine_root(f"dir:{tmp_path}")


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="needs the git history and tags")
def test_a_dir_ref_runs_the_engine_tree_in_that_folder(tmp_path: Path) -> None:
    import shutil

    try:
        release = engine_at.extract("engine-v0.2.0")
    except Exception as exc:
        pytest.skip(f"release not available: {exc}")
    copy = tmp_path / "copy"
    shutil.copytree(release, copy)
    allotment = copy / "engine" / "recount_engine" / "allotment.py"
    allotment.write_text(
        allotment.read_text("utf-8").replace("    return amount\n", "    return amount + 1\n"),
        encoding="utf-8",
    )
    household = {"fiscal_year": 2024, "unit_size": 1, "assets_cents": 0,
                 "categorically_eligible": True, "unearned_income_cents": 100000}  # fmt: skip
    record = [{"id": "a", "household": household}]
    tagged = engine_at.run("engine-v0.2.0", record)["a"]["allotment_cents"]
    assert engine_at.run(f"dir:{copy}", record)["a"]["allotment_cents"] == tagged + 1


def _outcome(status: str, cents: int | None) -> dict[str, Any]:
    return {"status": status, "allotment_cents": cents, "reasons": []}


def test_replay_remedies_underpaid_rows_and_queues_overpaid_rows(tmp_path: Path) -> None:
    from lookback.envelope import MONTH_RULE, Window
    from lookback.history import Determination
    from lookback.ledger import Ledger, verify
    from lookback.run import replay

    def row(unit: str, month: str) -> Determination:
        return Determination(f"{unit}/{month}", unit, month, f"{month}-01", {}, {})

    everyone = [row("U1", "2024-01"), row("U2", "2024-01"), row("U3", "2024-01"),
                row("U4", "2023-09"), row("U5", "2024-02"), row("U6", "2024-03")]  # fmt: skip
    issued = {"U1/2024-01": _outcome("ELIGIBLE", 21600), "U2/2024-01": _outcome("ELIGIBLE", 300),
              "U3/2024-01": _outcome("ELIGIBLE", 500), "U4/2023-09": _outcome("ELIGIBLE", 100),
              "U5/2024-02": _outcome("INCONCLUSIVE", None),
              "U6/2024-03": _outcome("ELIGIBLE", 500)}  # fmt: skip
    correct = {"U1/2024-01": _outcome("ELIGIBLE", 21700), "U2/2024-01": _outcome("ELIGIBLE", 200),
               "U3/2024-01": _outcome("ELIGIBLE", 500), "U4/2023-09": _outcome("ELIGIBLE", 900),
               "U5/2024-02": _outcome("ELIGIBLE", 100),
               "U6/2024-03": _outcome("ELIGIBLE", 600)}  # fmt: skip
    reference = {**correct, "U6/2024-03": _outcome("ELIGIBLE", 700)}
    ledger_path = tmp_path / "ledger.jsonl"
    window = Window("2024-10-15", MONTH_RULE, 12)
    result = replay(
        everyone, issued, correct, reference, lambda d: window, "r1", Ledger(ledger_path)
    )
    assert [(r.record_id, r.remedy_cents) for r in result.remedies] == [("U1/2024-01", 100)]
    assert [q["record"] for q in result.queue] == ["U2/2024-01"]
    assert result.verdicts == {"U1/2024-01": "UNDERPAID", "U2/2024-01": "OVERPAID",
                               "U3/2024-01": "UNCHANGED", "U5/2024-02": "INCONCLUSIVE",
                               "U6/2024-03": "DISAGREE"}  # fmt: skip
    assert [r["record"] for r in result.disagreements] == ["U6/2024-03"]
    assert result.outside_window == 1 and len(result.history_rows) == 6

    nobody = replay(everyone, issued, correct, reference, lambda d: None, "r1", Ledger(ledger_path))
    assert nobody.remedies == [] and set(nobody.verdicts.values()) == {"INCONCLUSIVE"}
    assert verify(ledger_path) is None


def test_records_name_the_facts_a_release_did_not_evaluate() -> None:
    from lookback.run import _ignored

    plain = {"id": "a", "status": "ELIGIBLE", "allotment_cents": 24000, "reasons": []}
    assert _ignored(plain, plain) == {}  # nothing added for a household with no newer fact
    older = {**plain, "ignored_fields": ["shelter_costs_verified"]}
    assert _ignored(older, plain) == {"issuing_release_ignored": ["shelter_costs_verified"]}
    assert _ignored(older, older) == {
        "issuing_release_ignored": ["shelter_costs_verified"],
        "fixed_release_ignored": ["shelter_costs_verified"],
    }


@pytest.mark.parametrize(
    ("issued", "fixed", "expected"),
    [
        (21200, {"if_costs_verified_allotment_cents": 27200}, True),
        (21200, {"if_costs_verified_allotment_cents": 21200}, False),
        (21200, {"if_costs_verified_allotment_cents": None}, False),
        (21200, {}, False),  # a release that predates the field
    ],
)
def test_a_higher_amount_only_if_verified_goes_to_a_person(
    issued: int, fixed: dict[str, Any], expected: bool
) -> None:
    from lookback.run import needs_verification

    assert needs_verification(issued, fixed) is expected


FIX_PRS = {"engine_pr": "https://github.com/Prashant-thakur77/recount/pull/1",
           "reference_pr": "https://github.com/Prashant-thakur77/recount/pull/2"}  # fmt: skip


def _appeal_at(path: Path, state: str) -> None:
    from lookback.ledger import Ledger
    from lookback.state_machine import Appeal

    appeal = Appeal("A-001", Ledger(path), people=frozenset({"owner"}),
                    merged_by=lambda pr: "owner")  # fmt: skip
    appeal.open("advocate", {})
    steps = ["triage", "reproduce", "fix", "review", "guard", "merged", "lookback",
             "remedy-proposed"]  # fmt: skip
    evidence: dict[str, dict[str, Any]] = {
        "fix": FIX_PRS, "merged": {"prs": [1, 2], "merged_by": "owner"},
    }  # fmt: skip
    for step in steps:
        appeal.move("owner" if step == "merged" else "agent", step,
                    evidence=evidence.get(step, {}))  # fmt: skip
        if step == state:
            return


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """GitHub's answer to "who merged this pull request", as the run asks it."""
    from lookback import state_machine

    merges = {"1": "owner", "2": "owner"}
    monkeypatch.setattr(state_machine, "github_merged_by", merges.get)
    return merges


def _argv(tmp_path: Path, *extra: str) -> list[str]:
    return ["--appeal", "A-001", "--seed", "1", "--as-of", "2024-10-15", "--releases", "r1",
            "--fixed", "r1", "--out", str(tmp_path / "runs"), *extra]  # fmt: skip


@pytest.mark.parametrize("ledger_state", [None, "guard"])
def test_remedies_are_not_proposed_before_a_person_merges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ledger_state: str | None
) -> None:
    from lookback import run as run_module

    ran: list[bool] = []

    def record(*args: Any) -> int:
        ran.append(True)
        return 0

    monkeypatch.setattr(run_module, "_run", record)
    argv = _argv(tmp_path)
    if ledger_state:
        _appeal_at(tmp_path / "appeal.jsonl", ledger_state)
        argv += ["--appeal-ledger", str(tmp_path / "appeal.jsonl")]
    assert run_module.main(argv) == 1 and ran == []


def _fake_run(args: Any, appeal: Any, out: Path) -> int:
    import json

    summary = {"ledger_head": {"seq": 9, "hash": "h"}, "remedy_rows": 8,
               "remedy_total_cents": 48000, "remedies_csv_sha256": "c",
               "stage": "preview" if args.preview else "proposed"}  # fmt: skip
    (out / "lookback.json").write_text(json.dumps(summary), "utf-8")
    return 0


def test_a_merged_appeal_gets_its_lookback_and_remedy_proposed_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, github: dict[str, str]
) -> None:
    from lookback import run as run_module
    from lookback.ledger import Ledger, verify
    from lookback.state_machine import Appeal

    monkeypatch.setattr(run_module, "_run", _fake_run)
    ledger = tmp_path / "appeal.jsonl"
    _appeal_at(ledger, "merged")
    assert run_module.main(_argv(tmp_path, "--appeal-ledger", str(ledger))) == 0
    assert Appeal("A-001", Ledger(ledger)).state == "remedy-proposed"
    assert Ledger(ledger).entries()[-1]["payload"]["evidence"]["remedy_total_cents"] == 48000
    assert verify(ledger) is None


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"2": None}, "GitHub records None as having merged #2"),  # half the fix is merged
        ({"2": "someone-else"}, "GitHub records 'someone-else'"),
    ],
)
def test_a_merge_github_no_longer_confirms_proposes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, github: dict[str, Any],
    capsys: pytest.CaptureFixture[str], change: dict[str, Any], why: str,
) -> None:  # fmt: skip
    from lookback import run as run_module

    monkeypatch.setattr(run_module, "_run", _fake_run)
    ledger = tmp_path / "appeal.jsonl"
    _appeal_at(ledger, "merged")
    github.update(change)
    assert run_module.main(_argv(tmp_path, "--appeal-ledger", str(ledger))) == 1
    assert why in capsys.readouterr().out
    assert not (tmp_path / "runs" / "A-001").exists()


def test_a_tampered_appeal_ledger_proposes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, github: dict[str, str]
) -> None:
    from lookback import run as run_module

    monkeypatch.setattr(run_module, "_run", _fake_run)
    ledger = tmp_path / "appeal.jsonl"
    _appeal_at(ledger, "merged")
    lines = ledger.read_text("utf-8").splitlines(keepends=True)
    ledger.write_text("".join(lines[:2] + lines[3:]), "utf-8")
    assert run_module.main(_argv(tmp_path, "--appeal-ledger", str(ledger))) == 1


@pytest.mark.parametrize("state", ["lookback", "remedy-proposed"])
def test_a_preview_never_runs_after_the_appeal_has_a_proposal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    from lookback import run as run_module

    monkeypatch.setattr(run_module, "_run", _fake_run)
    ledger = tmp_path / "appeal.jsonl"
    _appeal_at(ledger, state)
    assert run_module.main(_argv(tmp_path, "--appeal-ledger", str(ledger), "--preview")) == 1


@pytest.mark.parametrize(
    ("published", "allowed"),
    [
        ('{"stage": "preview"}', True),
        ('{"stage": "proposed"}', False),
        ('{"remedy_rows": 1}', False),  # a run from before the stage field: a real one
        ("not json", False),  # unreadable: a person looks at it
        (None, False),  # a folder with no summary
    ],
)
def test_a_preview_never_replaces_a_proposed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, published: str | None, allowed: bool
) -> None:
    from lookback import run as run_module

    monkeypatch.setattr(run_module, "_run", _fake_run)
    final = tmp_path / "runs" / "A-001"
    final.mkdir(parents=True)
    if published is not None:
        (final / "lookback.json").write_text(published, "utf-8")
    assert run_module.main(_argv(tmp_path, "--preview")) == (0 if allowed else 1)
    summary = final / "lookback.json"
    now = summary.read_text("utf-8") if summary.exists() else None
    assert (now != published) is allowed  # replaced by the new preview only when allowed
