"""E3 scoring and the answer-key precondition (lookback-audit steps 1 and 8)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from evals import e3_lookback
from evals.e3_lookback import (
    AuditStop,
    adverse_actions,
    choose_appellant,
    committed_hashes,
    is_ancestor,
    results_run_at,
    score,
)
from lookback import engine_at
from lookback.envelope import Remedy
from lookback.history import Determination
from lookback.ledger import Ledger
from lookback.run import Replay


def _remedy(record: str, issued: int, correct: int) -> Remedy:
    unit = record.split("/")[0]
    return Remedy(record, unit, record.split("/")[1], issued, correct, correct, correct - issued, 1)


def _key(underpaid: list[tuple[str, int, int]], overpaid: list[str]) -> dict[str, Any]:
    under = [
        {"record": r, "unit": r.split("/")[0], "month": r.split("/")[1],
         "issued_cents": i, "correct_cents": c}
        for r, i, c in underpaid
    ]  # fmt: skip
    over = [{"record": r, "unit": r.split("/")[0]} for r in overpaid]
    total = sum(c - i for _, i, c in underpaid)
    return {"underpaid": under, "overpaid": over, "counts": {"underpaid_cents": total}}


def test_precision_and_recall_on_rows_and_households() -> None:
    key = _key([("U1/2024-01", 100, 200), ("U1/2024-02", 100, 200), ("U2/2024-01", 0, 2300),
                ("U3/2024-01", 500, 600)], ["U9/2024-01"])  # fmt: skip
    result = Replay(
        remedies=[_remedy("U1/2024-01", 100, 200), _remedy("U1/2024-02", 100, 300),
                  _remedy("U2/2024-01", 0, 2300), _remedy("U4/2024-01", 0, 100)],
        queue=[{"record": "U9/2024-01"}],
        verdicts={"U3/2024-01": "DISAGREE"},
    )  # fmt: skip
    scored = score(key, result, "U2")
    rows = scored["rows"]
    assert rows["correct_remedies"] == 2  # U1/2024-02 has the wrong amount, U4 is not harmed
    assert rows["remedies_with_a_different_amount"] == 1
    assert rows["remedies_for_rows_not_in_the_key"] == 1
    # U1/2024-02 got a remedy with the wrong amount: reported, never counted as recovered
    assert rows["precision"] == 0.5 and rows["recall"] == 0.5
    assert rows["missed"] == 2  # U3 has no remedy, U1/2024-02 has one with another amount
    assert rows["missed_by_lookback_verdict"] == {
        "DISAGREE": 1, "REMEDY WITH A DIFFERENT AMOUNT": 1,
    }  # fmt: skip
    homes = scored["households"]
    # only U2's remedies are all exact: U1 has one with another amount, U4 is not harmed
    assert homes["precision"] == round(1 / 3, 6) and homes["recall"] == round(2 / 3, 6)
    assert scored["status_quo"]["households_recall"] == round(1 / 3, 6)
    assert scored["status_quo"]["rows_recall"] == 0.25
    assert scored["caseworker_queue"]["recall"] == 1.0


def test_a_class_that_only_over_pays_has_no_recall_number() -> None:
    scored = score(_key([], ["U1/2024-01"]), Replay(queue=[{"record": "U1/2024-01"}]), None)
    assert scored["rows"]["precision"] is None and scored["rows"]["recall"] is None
    assert scored["households"]["recall"] is None
    assert scored["status_quo"]["households_recall"] is None
    assert scored["caseworker_queue"]["precision"] == 1.0


def test_the_appellant_is_a_household_a_hearing_would_find_under_paid() -> None:
    history = [Determination(f"U{i}/2024-01", f"U{i}", "2024-01", "2024-01-01", {}, {})
               for i in range(20)]  # fmt: skip
    fixed = {d.record_id: {"status": "ELIGIBLE", "allotment_cents": 500} for d in history}
    issued = {d.record_id: {"status": "ELIGIBLE", "allotment_cents": 500} for d in history}
    issued["U7/2024-01"] = {"status": "ELIGIBLE", "allotment_cents": 400}
    issued["U8/2024-01"] = {"status": "ELIGIBLE", "allotment_cents": 600}
    chosen = choose_appellant("B1", 1, history, issued, fixed, fixed)
    assert chosen is not None and chosen.unit_id == "U7"
    issued["U7/2024-01"] = {"status": "ELIGIBLE", "allotment_cents": 500}
    assert choose_appellant("B1", 1, history, issued, fixed, fixed) is None


def test_the_run_stops_without_committed_hashes() -> None:
    with pytest.raises(AuditStop, match="missing"):
        committed_hashes("no-such-run")


def test_the_run_stops_when_a_key_does_not_match_its_committed_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not (e3_lookback.HASHES / f"{e3_lookback.RUN}.sha256").exists():
        pytest.skip("no committed hashes in this checkout")
    (tmp_path / e3_lookback.RUN).mkdir()
    (tmp_path / e3_lookback.RUN / "B1.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(e3_lookback, "KEYS", tmp_path)
    with pytest.raises(AuditStop, match="does not match"):
        committed_hashes(e3_lookback.RUN)


def test_the_headline_is_computed_from_the_per_class_results() -> None:
    from evals.e3_lookback import headline

    key = _key([("U1/2024-01", 100, 200), ("U2/2024-01", 0, 2300)], ["U9/2024-01"])
    result = Replay(remedies=[_remedy("U1/2024-01", 100, 200)], queue=[{"record": "U9/2024-01"}])
    lookback = {"negative_remedies": 0, "adverse_actions": 0}
    ran = score(key, result, "U1") | {"lookback": lookback}
    over_only = score(_key([], []), Replay(), None) | {"lookback": lookback}
    ran["scored"] = over_only["scored"] = True
    blocked = {"status": "INCOMPLETE", "scored": False, "reason": "no cited FY2023 table"}
    items = {i["label"]: i for i in headline({"B1": ran, "B2": over_only, "B3": blocked})}
    assert items["Bug classes run"]["value"] == 2 and items["Bug classes run"]["met"] is False
    incomplete = items["Bug classes INCOMPLETE (not replayed or scored, in no total below)"]
    assert incomplete["value"] == 1 and incomplete["met"] is False
    assert incomplete["classes"] == {"B3": "no cited FY2023 table"}
    assert items["Remedy precision (rows, classes run)"]["value"] == 1.0
    assert items["Recall of under-paid rows (classes run)"]["value"] == 0.5
    assert items["Recall of under-paid households (classes run)"]["value"] == 0.5
    assert (
        items["Status-quo recall of under-paid households (only the appellant fixed)"]["value"]
        == 0.5
    )
    assert items["Remedies proposed, total"] == {
        "label": "Remedies proposed, total", "value": 100, "unit": "cents",
    }  # fmt: skip
    assert items["Adverse actions"]["met"] is True
    for item in items.values():
        assert item["unit"] in {"rate", "count", "cents", "text"}
        assert isinstance(item["value"], int | float | str)


def test_a_household_with_only_wrong_amount_remedies_is_not_recovered() -> None:
    key = _key([("U1/2024-01", 100, 200), ("U2/2024-01", 0, 2300)], [])
    result = Replay(remedies=[_remedy("U1/2024-01", 100, 150), _remedy("U2/2024-01", 0, 2300)])
    scored = score(key, result, None)
    assert scored["rows"]["recall"] == 0.5 and scored["rows"]["missed"] == 1
    assert scored["rows"]["remedies_with_a_different_amount"] == 1
    assert scored["households"]["found"] == 1 and scored["households"]["recall"] == 0.5


def test_the_hash_commit_ancestry_is_checked_not_assumed() -> None:
    try:
        head = e3_lookback._git("rev-parse", "HEAD")
    except Exception:
        pytest.skip("needs the git history")
    assert is_ancestor(head, head) is True
    assert is_ancestor("0" * 40, head) is False


def test_adverse_actions_are_counted_from_the_ledger(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "ledger.jsonl")
    ledger.append("lookback", "run-start", {})
    ledger.append("issuer", "issuance", {"record": "U1/2024-01"})
    ledger.append("lookback", "remedy-proposed", {"record": "U1/2024-01", "remedy_cents": 100})
    ledger.append("lookback", "caseworker-queue", {"record": "U2/2024-01", "action": "none"})
    assert adverse_actions(tmp_path / "ledger.jsonl") == 0
    ledger.append("lookback", "caseworker-queue", {"record": "U3/2024-01", "action": "reduce"})
    ledger.append("lookback", "close-case", {"record": "U4/2024-01"})
    assert adverse_actions(tmp_path / "ledger.jsonl") == 2


def _fake_mutant_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, adverse: bool = False
) -> tuple[dict[str, Any], Replay]:
    monkeypatch.setattr(e3_lookback, "ROOT", tmp_path)
    monkeypatch.setattr(e3_lookback, "WORK", tmp_path / "work")
    monkeypatch.setattr(e3_lookback, "EVIDENCE", tmp_path / "evidence")

    @contextmanager
    def fake_sandbox(mutant_id: str) -> Iterator[Path]:
        yield tmp_path

    history = [Determination("U1/2024-01", "U1", "2024-01", "2024-01-01", {}, {})]
    outcome = {"U1/2024-01": {"status": "ELIGIBLE", "allotment_cents": 500}}

    def fake_replay(*args: Any) -> Replay:
        ledger = args[-1]
        if adverse:
            ledger.append("lookback", "close-case", {"record": "U1/2024-01"})
        return Replay(history_rows=['{"unit_id": "U1"}'])

    monkeypatch.setattr(e3_lookback, "sandbox", fake_sandbox)
    monkeypatch.setattr(engine_at, "run", lambda release, rows: outcome)
    monkeypatch.setattr(e3_lookback, "replay", fake_replay)
    args = argparse.Namespace(run="r2", seed=1, as_of="2024-10-15")
    summary, result, _ = e3_lookback.run_mutant("B2", args, history, [], outcome, outcome)
    return summary, result


def test_a_new_run_keeps_earlier_runs_evidence_and_drops_the_bulk_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    earlier = tmp_path / "evidence" / "r1" / "B2" / "lookback.json"
    earlier.parent.mkdir(parents=True)
    earlier.write_text('{"run": "r1"}', encoding="utf-8")
    summary, result = _fake_mutant_run(tmp_path, monkeypatch)
    assert earlier.read_text(encoding="utf-8") == '{"run": "r1"}'
    written = json.loads((tmp_path / "evidence" / "r2" / "B2" / "lookback.json").read_text())
    assert written["issued_history_rows_sha256"] == summary["issued_history_rows_sha256"]
    assert result.history_rows == []  # hashed, then released before the next class runs
    assert summary["adverse_actions"] == 0 and summary["ledger"]["verified"] is True


def test_an_adverse_ledger_entry_is_reported_not_hardcoded_to_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary, _ = _fake_mutant_run(tmp_path, monkeypatch, adverse=True)
    assert summary["adverse_actions"] == 1


def test_a_household_remedied_for_a_month_it_was_not_harmed_is_not_precise() -> None:
    key = _key([("U1/2024-01", 100, 200)], [])
    result = Replay(remedies=[_remedy("U1/2024-02", 100, 200)])
    homes = score(key, result, None)["households"]
    assert homes["precision"] == 0.0 and homes["recall"] == 0.0


def test_only_a_result_for_the_same_run_blocks_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    if not (e3_lookback.HASHES / f"{e3_lookback.RUN}.sha256").exists():
        pytest.skip("no committed hashes in this checkout")
    try:
        e3_lookback._git("log", "-1", "--format=%H", "--", "evals/answer_keys")
    except Exception:
        pytest.skip("needs the git history")
    monkeypatch.setattr(e3_lookback, "results_run_at", lambda commit: e3_lookback.RUN)
    with pytest.raises(AuditStop, match="already existed"):
        committed_hashes(e3_lookback.RUN)
    monkeypatch.setattr(e3_lookback, "results_run_at", lambda commit: "an-earlier-run")
    try:
        committed_hashes(e3_lookback.RUN)
    except AuditStop as exc:  # a checkout without the git-ignored keys stops later, not here
        assert "already existed" not in str(exc)


def test_the_results_run_is_read_from_the_commit() -> None:
    try:
        head = e3_lookback._git("rev-parse", "HEAD")
    except Exception:
        pytest.skip("needs the git history")
    assert results_run_at("0" * 40) is None
    on_disk = json.loads(e3_lookback.OUT.read_text(encoding="utf-8"))["run"]
    assert results_run_at(head) in (on_disk, None)
