"""The ledger detects every kind of tampering; corrections keep the chain valid."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from lookback.cli import main
from lookback.ledger import Ledger, LedgerError, canonical, head_path, verify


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
    lines[2] = canonical(entry).decode()
    return lines


def _edit_payload(lines: list[str]) -> list[str]:
    entry = json.loads(lines[2])
    entry["payload"]["issued_cents"] = 1
    lines[2] = canonical(entry).decode()
    return lines


def _edit_payload_and_hashes(lines: list[str]) -> list[str]:
    from lookback.ledger import entry_hash, sha256

    entry = json.loads(lines[2])
    entry["payload"]["issued_cents"] = 1
    entry["payload_hash"] = sha256(canonical(entry["payload"]))
    entry["hash"] = entry_hash(entry)
    lines[2] = canonical(entry).decode()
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
    fourth = ledger.entries()[3]  # the head still names entry 4: entry 5 landed, the head did not
    head_path(ledger.path).write_text(json.dumps({"seq": 4, "hash": fourth["hash"]}), "utf-8")
    assert verify(ledger.path) is not None
    assert main(["ledger", "repair-head", str(ledger.path)]) == 0
    assert verify(ledger.path) is None


def test_repair_is_refused_when_the_chain_itself_is_broken(ledger: Ledger) -> None:
    _rewrite(ledger, _edit_payload)
    assert main(["ledger", "repair-head", str(ledger.path)]) == 1


def test_a_missing_head_with_a_cut_chain_is_detected(ledger: Ledger) -> None:
    head_path(ledger.path).unlink()
    _rewrite(ledger, lambda lines: lines[:2])
    broken = verify(ledger.path)
    assert broken is not None and "head file is missing" in broken.reason


def test_an_append_cannot_re_anchor_a_cut_chain(ledger: Ledger) -> None:
    _rewrite(ledger, lambda lines: lines[:3])
    with pytest.raises(LedgerError, match="head records seq 5"):
        Ledger(ledger.path).append("lookback", "issuance", {"unit": "X"}, ts="t")
    head_path(ledger.path).unlink()
    with pytest.raises(LedgerError, match="no head"):
        Ledger(ledger.path).append("lookback", "issuance", {"unit": "X"}, ts="t")


def test_repair_cannot_re_anchor_a_cut_chain(ledger: Ledger) -> None:
    published = ledger.entries()[-1]["hash"]
    _rewrite(ledger, lambda lines: lines[:3])
    assert main(["ledger", "repair-head", str(ledger.path)]) == 1  # head is ahead of the chain
    head_path(ledger.path).unlink()
    assert main(["ledger", "repair-head", str(ledger.path)]) == 1  # no head, no anchor
    assert main(["ledger", "repair-head", str(ledger.path), "--anchor", published]) == 1


def test_a_published_anchor_catches_a_rewritten_tail(ledger: Ledger) -> None:
    published = ledger.entries()[-1]["hash"]
    assert main(["ledger", "verify", str(ledger.path), "--anchor", published]) == 0
    # Cut the end and rewrite the head to match: the chain and head agree, the anchor does not.
    _rewrite(ledger, lambda lines: lines[:3])
    third = ledger.entries()[-1]
    head_path(ledger.path).write_text(json.dumps({"seq": 3, "hash": third["hash"]}), "utf-8")
    assert verify(ledger.path) is None
    broken = verify(ledger.path, anchor=published)
    assert broken is not None and "anchor" in broken.reason
    assert main(["ledger", "verify", str(ledger.path), "--anchor", published]) == 1


def test_appends_from_two_writers_keep_one_chain(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    first, second = Ledger(path), Ledger(path)
    for i in range(10):
        (first if i % 2 else second).append("lookback", "issuance", {"i": i}, ts="t")
    assert verify(path) is None
    assert [e["seq"] for e in first.entries()] == list(range(1, 11))


def test_concurrent_processes_keep_one_chain(tmp_path: Path) -> None:
    import multiprocessing

    path = tmp_path / "ledger.jsonl"
    ctx = multiprocessing.get_context("spawn")
    workers = [ctx.Process(target=_append_many, args=(path, w)) for w in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(timeout=120)
    assert all(w.exitcode == 0 for w in workers)
    assert verify(path) is None and len(Ledger(path).entries()) == 100


def _append_many(path: Path, worker: int) -> None:
    book = Ledger(path)
    for i in range(25):
        book.append("lookback", "issuance", {"worker": worker, "i": i}, ts="t")


def test_non_json_numbers_are_refused_on_append(tmp_path: Path) -> None:
    book = Ledger(tmp_path / "ledger.jsonl")
    with pytest.raises(ValueError):
        book.append("lookback", "issuance", {"amount": float("nan")}, ts="t")
    assert not book.path.exists() or book.path.read_text("utf-8") == ""


@pytest.mark.parametrize(
    "change",
    [
        lambda line: line.replace('{"action"', '{"actor":"someone else","action"', 1),
        lambda line: line.replace('"issued_cents":10002', '"issued_cents":NaN', 1),
        lambda line: line.replace(":", ": ", 1),
    ],
    ids=["duplicate-key", "nan", "re-encoded"],
)
def test_non_canonical_lines_are_tampering(ledger: Ledger, change: Callable[[str], str]) -> None:
    _rewrite(ledger, lambda lines: [*lines[:2], change(lines[2]), *lines[3:]])
    broken = verify(ledger.path)
    assert broken is not None and broken.line == 3


def test_deeply_nested_entries_are_reported_not_raised(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    path.write_text("[" * 100000 + "]" * 100000 + "\n", encoding="utf-8")
    broken = verify(path)
    assert broken is not None and broken.line == 1
    assert main(["ledger", "verify", str(path)]) == 1


def test_a_long_lived_writer_cannot_extend_a_cut_chain(ledger: Ledger) -> None:
    """The cached tail is not trusted once the file no longer ends where the writer left it."""
    _rewrite(ledger, lambda lines: lines[:3])  # head still says seq 5
    with pytest.raises(LedgerError, match="head records seq 5"):
        ledger.append("lookback", "issuance", {"unit": "X"}, ts="t")


def test_line_separator_characters_inside_a_payload_are_not_line_breaks(tmp_path: Path) -> None:
    book = Ledger(tmp_path / "ledger.jsonl")
    separators = "".join(chr(c) for c in (0x2028, 0x2029, 0x85))
    book.append("caseworker", "correction", {"reason": f"a{separators}b"}, ts="t")
    book.append("lookback", "issuance", {"unit": "U"}, ts="t")
    assert verify(book.path) is None
    assert [e["seq"] for e in Ledger(book.path).entries()] == [1, 2]
    Ledger(book.path).append("lookback", "issuance", {"unit": "V"}, ts="t")
    assert verify(book.path) is None


def test_an_escaped_lone_surrogate_is_reported_not_raised(ledger: Ledger) -> None:
    def swap(lines: list[str]) -> list[str]:
        lines[2] = lines[2].replace('"U2"', '"\\ud800"', 1)
        return lines

    _rewrite(ledger, swap)
    broken = verify(ledger.path)
    assert broken is not None and broken.line == 3
    assert main(["ledger", "verify", str(ledger.path)]) == 1


@pytest.mark.parametrize("head", ['{"seq": true, "hash": "H"}', '{"seq": 1, "hash": 7}'])
def test_a_malformed_head_fails_verification(tmp_path: Path, head: str) -> None:
    book = Ledger(tmp_path / "ledger.jsonl")
    entry = book.append("lookback", "issuance", {"unit": "U"}, ts="t")
    head_path(book.path).write_text(head.replace('"H"', json.dumps(entry["hash"])), "utf-8")
    broken = verify(book.path)
    assert broken is not None and "integer seq" in broken.reason


def test_verification_waits_for_a_writer_holding_the_lock(ledger: Ledger) -> None:
    import fcntl
    import threading

    from lookback.ledger import audit

    lock = ledger.path.with_name(ledger.path.name + ".lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    results: list[object] = []
    reader = threading.Thread(target=lambda: results.append(audit(ledger.path)))
    reader.start()
    reader.join(timeout=0.5)
    assert reader.is_alive() and results == []  # the audit waits for the writer
    fcntl.flock(lock, fcntl.LOCK_UN)
    lock.close()
    reader.join(timeout=10)
    assert results and getattr(results[0], "broken", "x") is None


def test_the_cli_reports_count_and_head_from_one_pass(
    ledger: Ledger, capsys: pytest.CaptureFixture[str]
) -> None:
    last = ledger.entries()[-1]["hash"]
    assert main(["ledger", "verify", str(ledger.path)]) == 0
    assert capsys.readouterr().out.strip() == f"ok: 5 entries, chain intact; head hash {last}"


def test_verification_streams_without_reading_the_whole_file(
    ledger: Ledger, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lookback.ledger import audit

    whole_file_reads = (Path.read_text, Path.read_bytes)

    def guarded(original: object) -> object:
        def read(self: Path, *args: object, **kwargs: object) -> object:
            assert self != ledger.path, "the whole ledger was read into memory"
            return original(self, *args, **kwargs)  # type: ignore[operator]

        return read

    monkeypatch.setattr(Path, "read_text", guarded(whole_file_reads[0]))
    monkeypatch.setattr(Path, "read_bytes", guarded(whole_file_reads[1]))
    assert audit(ledger.path).broken is None


def test_the_head_file_is_readable_by_others(ledger: Ledger) -> None:
    assert head_path(ledger.path).stat().st_mode & 0o777 == 0o644


def test_verification_waits_for_a_first_write_in_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl
    import threading
    import types

    from lookback import ledger as ledger_module
    from lookback.ledger import audit

    waiting = threading.Event()

    def flock(handle: object, operation: int) -> None:
        if operation == fcntl.LOCK_SH:
            waiting.set()  # the audit has reached the shared lock instead of returning early
        fcntl.flock(handle, operation)  # type: ignore[arg-type]

    shim = types.SimpleNamespace(
        flock=flock, LOCK_SH=fcntl.LOCK_SH, LOCK_EX=fcntl.LOCK_EX, LOCK_UN=fcntl.LOCK_UN
    )
    monkeypatch.setattr(ledger_module, "fcntl", shim)
    book = Ledger(tmp_path / "ledger.jsonl")
    lock = book.path.with_name(book.path.name + ".lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX)  # a writer holds the lock but has not created the ledger
    results: list[object] = []
    reader = threading.Thread(target=lambda: results.append(audit(book.path)), daemon=True)
    try:
        reader.start()
        assert waiting.wait(timeout=5), f"the audit did not wait for the writer: {results}"
        assert results == []
        entry = book._append("lookback", "issuance", {"unit": "U0"}, ts="t")
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    reader.join(timeout=10)
    assert results and getattr(results[0], "broken", "x") is None
    assert getattr(results[0], "head_hash", None) == entry["hash"]
