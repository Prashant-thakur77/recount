"""The ledger detects every kind of tampering; corrections keep the chain valid."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from lookback.cli import main
from lookback.ledger import Ledger, verify


@pytest.fixture
def ledger(tmp_path: Path) -> Ledger:
    book = Ledger(tmp_path / "ledger.jsonl")
    for i in range(5):
        book.append("lookback", "issuance", {"unit": f"U{i}", "issued_cents": 10000 + i}, ts="t")
    return book


def _rewrite(book: Ledger, change: Callable[[list[str]], list[str]]) -> None:
    lines = book.path.read_text("utf-8").splitlines()
    book.path.write_text("\n".join(change(lines)) + "\n", "utf-8")


def test_a_clean_chain_verifies(ledger: Ledger) -> None:
    assert verify(ledger.path) is None
    assert main(["ledger", "verify", str(ledger.path)]) == 0


def _edit_hash_only(lines: list[str]) -> list[str]:
    entry = json.loads(lines[2])
    entry["hash"] = "f" * 64
    lines[2] = json.dumps(entry)
    return lines


def _edit_payload(lines: list[str]) -> list[str]:
    entry = json.loads(lines[2])
    entry["payload"]["issued_cents"] = 1
    lines[2] = json.dumps(entry)
    return lines


def _edit_payload_and_hashes(lines: list[str]) -> list[str]:
    from lookback.ledger import canonical, entry_hash, sha256

    entry = json.loads(lines[2])
    entry["payload"]["issued_cents"] = 1
    entry["payload_hash"] = sha256(canonical(entry["payload"]))
    entry["hash"] = entry_hash(entry)
    lines[2] = json.dumps(entry)
    return lines


@pytest.mark.parametrize(
    ("change", "first_bad_line"),
    [
        (_edit_hash_only, 3),
        (_edit_payload, 3),
        (_edit_payload_and_hashes, 4),  # recomputed hashes still break the next link
        (lambda lines: lines[:2] + lines[3:], 3),  # deleted entry
        (lambda lines: [lines[1], lines[0], *lines[2:]], 1),  # reordered
        (lambda lines: [*lines[:2], lines[1], *lines[2:]], 3),  # inserted duplicate
    ],
)
def test_tampering_is_detected_at_the_first_broken_link(
    ledger: Ledger, change: Callable[[list[str]], list[str]], first_bad_line: int
) -> None:
    _rewrite(ledger, change)
    broken = verify(ledger.path)
    assert broken is not None and broken.line == first_bad_line
    assert main(["ledger", "verify", str(ledger.path)]) == 1


def test_a_correction_points_back_and_keeps_the_chain_valid(ledger: Ledger) -> None:
    entry = ledger.correct("caseworker", 2, "wrong month recorded", {"month": "2024-03"})
    assert entry["payload"]["corrects"] == 2 and entry["action"] == "correction"
    assert ledger.entries()[1]["payload"]["issued_cents"] == 10001  # original untouched
    assert verify(ledger.path) is None


def test_correcting_a_missing_entry_is_refused(ledger: Ledger) -> None:
    with pytest.raises(KeyError):
        ledger.correct("caseworker", 99, "nothing there", {})


def test_the_ledger_offers_no_way_to_remove_or_rewrite() -> None:
    public = {name for name in dir(Ledger) if not name.startswith("_")}
    assert public == {"append", "correct", "entries"}


def test_cutting_entries_off_the_end_is_detected(ledger: Ledger) -> None:
    _rewrite(ledger, lambda lines: lines[:3])
    broken = verify(ledger.path)
    assert broken is not None and "removed from the end" in broken.reason


@pytest.mark.parametrize("line", ["null", "[]", '"text"', '{"seq": 1}', '{"seq": true, "ts": "t"}'])
def test_malformed_or_incomplete_entries_are_reported_not_raised(tmp_path: Path, line: str) -> None:
    path = tmp_path / "ledger.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    broken = verify(path)
    assert broken is not None and broken.line == 1


def test_invalid_utf8_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    path.write_bytes(b"\xff\xfe\n")
    broken = verify(path)
    assert broken is not None and "UTF-8" in broken.reason


def test_a_correction_cannot_name_a_different_entry(ledger: Ledger) -> None:
    with pytest.raises(ValueError):
        ledger.correct("caseworker", 2, "reason", {"corrects": 4})


def test_appending_many_entries_stays_linear(tmp_path: Path) -> None:
    book = Ledger(tmp_path / "big.jsonl")
    for i in range(5000):
        book.append("lookback", "issuance", {"i": i}, ts="t")
    assert verify(book.path) is None


def test_an_interrupted_append_is_flagged_then_repairable(ledger: Ledger) -> None:
    from lookback.ledger import head_path

    head_path(ledger.path).write_text('{"seq": 4, "hash": "stale"}\n', "utf-8")
    assert verify(ledger.path) is not None
    assert main(["ledger", "repair-head", str(ledger.path)]) == 0
    assert verify(ledger.path) is None


def test_repair_is_refused_when_the_chain_itself_is_broken(ledger: Ledger) -> None:
    _rewrite(ledger, _edit_payload)
    assert main(["ledger", "repair-head", str(ledger.path)]) == 1
