"""E3 scoring and the answer-key precondition (lookback-audit steps 1 and 8)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from evals import e3_lookback
from evals.e3_lookback import AuditStop, choose_appellant, committed_hashes, score
from lookback.envelope import Remedy
from lookback.history import Determination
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
    assert rows["precision"] == 0.5 and rows["recall"] == 0.75
    assert rows["missed_by_lookback_verdict"] == {"DISAGREE": 1}
    homes = scored["households"]
    assert homes["precision"] == round(2 / 3, 6) and homes["recall"] == round(2 / 3, 6)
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
    items = {i["label"]: i for i in headline({"B1": ran, "B2": over_only, "B3": {}})}
    assert items["Bug classes run"]["value"] == 2 and items["Bug classes run"]["met"] is False
    assert items["Remedy precision (rows, all classes)"]["value"] == 1.0
    assert items["Recall of under-paid rows (all classes)"]["value"] == 0.5
    assert items["Recall of under-paid households (all classes)"]["value"] == 0.5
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
