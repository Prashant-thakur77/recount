"""Append-only, hash-chained ledger of every lookback action (SPEC 6 step 7).

Each JSONL entry is {seq, ts, actor, action, payload, payload_hash, prev_hash, hash}. `hash`
covers every other field, and `prev_hash` is the previous entry's hash, so editing, deleting,
inserting or reordering any entry breaks the chain at that point. A head file beside the ledger
(`<name>.head`) records the last seq and hash, so cutting entries off the end is caught too.
Because a head file can be rewritten along with the ledger, each lookback run also publishes the
head hash in its own evidence; `verify(..., anchor=<hash>)` (CLI `--anchor`) then checks that an
independently kept hash is still in the chain.

Every line must be the canonical JSON of its entry (sorted keys, no spaces, no NaN), so duplicate
keys or any other re-encoding of an entry is reported as tampering. Writers take a file lock and
check the head before appending, so an append can never re-anchor a chain whose end was cut.

The API only appends: a correction is a new entry whose payload names the `seq` it corrects.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GENESIS = "0" * 64
FIELDS: dict[str, type | tuple[type, ...]] = {
    "seq": int,
    "ts": str,
    "actor": str,
    "action": str,
    "payload": dict,
    "payload_hash": str,
    "prev_hash": str,
    "hash": str,
}


def canonical(value: Any) -> bytes:
    """Stable JSON bytes: sorted keys, no whitespace, UTF-8."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


class LedgerError(ValueError):
    """The ledger or its head is not in a state that can be safely appended to or repaired."""


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-JSON number {name}")


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _strict_loads(line: str) -> Any:
    return json.loads(line, parse_constant=_reject_constant, object_pairs_hook=_no_duplicates)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry_hash(entry: dict[str, Any]) -> str:
    return sha256(canonical({k: v for k, v in entry.items() if k != "hash"}))


def head_path(path: Path) -> Path:
    return path.with_name(path.name + ".head")


def _write_head(path: Path, seq: int, digest: str) -> None:
    """Replace the head file atomically through a temporary file of its own."""
    head = head_path(path)
    fd, temp = tempfile.mkstemp(prefix=f".{head.name}.", dir=head.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"seq": seq, "hash": digest}) + "\n")
    os.chmod(temp, 0o644)  # mkstemp makes the file private; the head is published evidence
    os.replace(temp, head)


def _read_head(path: Path) -> dict[str, Any] | None:
    head = head_path(path)
    if not head.exists():
        return None
    try:
        recorded = json.loads(head.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LedgerError(f"head file is not valid JSON: {exc}") from exc
    seq = recorded.get("seq") if isinstance(recorded, dict) else None
    if (
        not isinstance(recorded, dict)
        or not isinstance(seq, int)
        or isinstance(seq, bool)
        or not isinstance(recorded.get("hash"), str)
    ):
        raise LedgerError("head file does not record an integer seq and a hash")
    return recorded


def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    """One writer at a time for this ledger, across processes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock_path(path).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def _reading(path: Path) -> Iterator[None]:
    """A shared lock while auditing, so the ledger and its head are read as one state.

    Creates nothing: a ledger that has never had a writer has no lock file to wait on.
    """
    try:
        lock = _lock_path(path).open("r")
    except FileNotFoundError:
        yield
        return
    with lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        yield


def _lines(path: Path) -> Iterator[tuple[int, bytes]]:
    """(line number, bytes) for each non-blank line, streamed and split on "\n" only.

    Canonical entries may hold U+2028, U+2029 or U+0085 inside strings; those are not line
    breaks here, as they would be for str.splitlines().
    """
    with path.open("rb") as handle:
        for number, raw in enumerate(handle, start=1):
            line = raw[:-1] if raw.endswith(b"\n") else raw
            if line.strip():
                yield number, line


def repair_head(path: Path, anchor: str | None = None) -> dict[str, Any]:
    """Re-anchor the head on the chain's last entry after an interrupted append.

    Only a head that lags an intact chain can be moved forward: the entry the old head names
    (or, when the head file is gone, the `anchor` hash a person supplies from a published run)
    must still be in the chain. A chain whose end was cut can therefore never be re-anchored.
    """
    with _locked(path):
        broken = audit(path, check_head=False, lock=False).broken
        if broken is not None:
            raise LedgerError(f"chain is broken at line {broken.line}: {broken.reason}")
        entries = _entries(path)
        if not entries:
            raise LedgerError("ledger is empty")
        recorded = _read_head(path)
        if recorded is None and anchor is None:
            raise LedgerError("the head file is missing: give --anchor with a published head hash")
        wanted = anchor if anchor is not None else recorded.get("hash") if recorded else None
        position = next((e for e in entries if e["hash"] == wanted), None)
        if position is None:
            raise LedgerError("the anchor is not in the chain: entries were removed or rewritten")
        if recorded is not None and position["seq"] != recorded["seq"]:
            raise LedgerError("the head's seq does not match its hash")
        last = entries[-1]
        _write_head(path, last["seq"], last["hash"])
        return {"seq": last["seq"], "hash": last["hash"]}


def _entries(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line.decode("utf-8")) for _, line in _lines(path)]


@dataclass(frozen=True)
class Break:
    line: int
    seq: int | None
    reason: str


class Ledger:
    """Append-only. There is deliberately no method to remove or rewrite an entry."""

    def __init__(self, path: Path) -> None:
        self.path = path
        # (seq, hash) of the last entry and the file size right after this instance wrote it.
        self._tail: tuple[int, str] | None = None
        self._size: int | None = None

    def entries(self) -> list[dict[str, Any]]:
        return _entries(self.path)

    def _last(self) -> tuple[int, str]:
        """The chain's tail, which must be exactly what the head records (called under the lock).

        The cached tail is reused only while the head still matches it, so another writer's
        append is picked up, and a chain whose end was cut (head ahead of the file) or whose head
        is missing is refused instead of being silently re-anchored by the next append.
        """
        recorded = _read_head(self.path)
        head = (recorded["seq"], recorded.get("hash")) if recorded else None
        cached = self._tail
        size = self.path.stat().st_size if self.path.exists() else 0
        if (
            cached is not None
            and head is not None
            and head[0] == cached[0]
            and head[1] == cached[1]
            and size == self._size  # the file still ends where this instance left it
        ):
            return cached
        entries = self.entries()
        tail = (entries[-1]["seq"], entries[-1]["hash"]) if entries else (0, GENESIS)
        if head is None and entries:
            raise LedgerError("the ledger has entries but no head file: run ledger verify")
        if head is not None and head != tail:
            raise LedgerError(
                f"the head records seq {head[0]} but the chain ends at seq {tail[0]}: "
                "run ledger verify (and repair-head only if an append was interrupted)"
            )
        self._tail, self._size = tail, size
        return tail

    def append(
        self, actor: str, action: str, payload: dict[str, Any], ts: str | None = None
    ) -> dict[str, Any]:
        with _locked(self.path):
            return self._append(actor, action, payload, ts)

    def _append(
        self, actor: str, action: str, payload: dict[str, Any], ts: str | None
    ) -> dict[str, Any]:
        seq, previous = self._last()
        entry: dict[str, Any] = {
            "seq": seq + 1,
            "ts": ts or dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "actor": actor,
            "action": action,
            "payload": payload,
            "payload_hash": sha256(canonical(payload)),
            "prev_hash": previous,
        }
        entry["hash"] = entry_hash(entry)  # raises on NaN or infinity before anything is written
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(canonical(entry).decode() + "\n")
        self._tail = (entry["seq"], entry["hash"])
        self._size = self.path.stat().st_size
        _write_head(self.path, entry["seq"], entry["hash"])
        return entry

    def correct(self, actor: str, seq: int, reason: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Record a correction of entry `seq` as a new entry; the original stays as it was."""
        if {"corrects", "reason"} & payload.keys():
            raise ValueError("the payload may not set 'corrects' or 'reason'")
        if not any(e["seq"] == seq for e in self.entries()):
            raise KeyError(f"no ledger entry {seq} to correct")
        return self.append(actor, "correction", {**payload, "corrects": seq, "reason": reason})


def _shape_error(entry: object) -> str | None:
    if not isinstance(entry, dict):
        return "entry is not a JSON object"
    for name, kind in FIELDS.items():
        if name not in entry:
            return f"missing field {name!r}"
        value = entry[name]
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            return f"field {name!r} has the wrong type"
    extra = set(entry) - set(FIELDS)
    return f"unexpected fields {sorted(extra)}" if extra else None


@dataclass(frozen=True)
class Audit:
    broken: Break | None
    entries: int
    head_hash: str | None


def verify(path: Path, *, check_head: bool = True, anchor: str | None = None) -> Break | None:
    """The first broken link in the chain, or None when the whole chain is intact."""
    return audit(path, check_head=check_head, anchor=anchor).broken


def audit(
    path: Path, *, check_head: bool = True, anchor: str | None = None, lock: bool = True
) -> Audit:
    """Re-hash the whole chain, streaming, under a shared lock so a writer cannot interleave.

    With `check_head` the head file must exist and name the chain's last entry. With `anchor`,
    a hash kept outside the ledger (for example the `ledger_head` a lookback run published) must
    be the hash of some entry in the chain.

    The ledger's existence is checked under the lock, so a first append that holds the lock but
    has not yet created the file is waited for rather than reported as a missing ledger.
    """
    if not lock:
        return _audit(path, check_head, anchor)
    with _reading(path):
        return _audit(path, check_head, anchor)


def _audit(path: Path, check_head: bool, anchor: str | None) -> Audit:
    if not path.exists():
        return Audit(Break(0, None, "ledger file is missing"), 0, None)
    previous, expected_seq, last_line = GENESIS, 1, 0
    anchor_found = False

    def broken(line: int, seq: int | None, reason: str) -> Audit:
        return Audit(Break(line, seq, reason), expected_seq - 1, None)

    for number, raw in _lines(path):
        last_line = number
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            return broken(number, None, f"not valid UTF-8: {exc}")
        try:
            entry = _strict_loads(line)
        except (ValueError, RecursionError) as exc:  # JSONDecodeError is a ValueError
            return broken(number, None, f"not valid ledger JSON: {str(exc)[:200]}")
        problem = _shape_error(entry)
        if problem:
            seq = entry.get("seq") if isinstance(entry, dict) else None
            return broken(number, seq if isinstance(seq, int) else None, problem)
        seq = entry["seq"]
        try:
            # UnicodeEncodeError (a lone surrogate) is a ValueError and lands here too.
            if line != canonical(entry).decode():
                return broken(number, seq, "line is not the canonical JSON of its entry")
        except (ValueError, RecursionError) as exc:
            return broken(number, seq, f"entry cannot be canonicalised: {str(exc)[:200]}")
        if seq != expected_seq:
            return broken(number, seq, f"sequence {seq} where {expected_seq} was expected")
        if entry["prev_hash"] != previous:
            return broken(number, seq, "prev_hash does not match the previous entry's hash")
        if entry["payload_hash"] != sha256(canonical(entry["payload"])):
            return broken(number, seq, "payload does not match payload_hash")
        if entry["hash"] != entry_hash(entry):
            return broken(number, seq, "entry hash does not match its contents")
        anchor_found = anchor_found or entry["hash"] == anchor
        previous = entry["hash"]
        expected_seq += 1

    count = expected_seq - 1
    head_hash = previous if count else None
    if anchor is not None and not anchor_found:
        reason = "the anchor hash is not in the chain: entries were removed"
        return Audit(Break(last_line, None, reason), count, head_hash)
    if not check_head:
        return Audit(None, count, head_hash)
    try:
        recorded = _read_head(path)
    except LedgerError as exc:
        return Audit(Break(last_line, None, str(exc)), count, head_hash)
    if recorded is None:
        reason = "head file is missing: the end of the chain is unanchored"
        return Audit(Break(last_line, None, reason), count, head_hash)
    if recorded["seq"] != count or recorded["hash"] != previous:
        cut = recorded["seq"] > count
        reason = f"chain ends at seq {count} but the head records {recorded['seq']}: " + (
            "entries were removed from the end" if cut else "the head does not match"
        )
        return Audit(Break(last_line, count, reason), count, head_hash)
    return Audit(None, count, head_hash)
