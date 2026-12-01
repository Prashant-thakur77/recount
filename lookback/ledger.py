"""Append-only, hash-chained ledger of every lookback action (SPEC 6 step 7).

Each JSONL entry is {seq, ts, actor, action, payload, payload_hash, prev_hash, hash}. `hash`
covers every other field, and `prev_hash` is the previous entry's hash, so editing, deleting,
inserting or reordering any entry breaks the chain at that point. A head file beside the ledger
(`<name>.head`) records the last seq and hash, so cutting entries off the end is caught too; the
head hash is also published with each lookback run as an external anchor.

The API only appends: a correction is a new entry whose payload names the `seq` it corrects.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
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
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry_hash(entry: dict[str, Any]) -> str:
    return sha256(canonical({k: v for k, v in entry.items() if k != "hash"}))


def head_path(path: Path) -> Path:
    return path.with_name(path.name + ".head")


def _write_head(path: Path, seq: int, digest: str) -> None:
    """Replace the head file atomically, so it is never partly written."""
    head = head_path(path)
    temp = head.with_name(head.name + ".tmp")
    temp.write_text(json.dumps({"seq": seq, "hash": digest}) + "\n", encoding="utf-8")
    os.replace(temp, head)


def repair_head(path: Path) -> dict[str, Any]:
    """Re-anchor the head on the chain's last entry after an interrupted append.

    Refused unless every entry in the chain verifies on its own, so it cannot hide an edit,
    deletion or reordering; only a head that lags the intact chain can be repaired.
    """
    broken = verify(path, check_head=False)
    if broken is not None:
        raise ValueError(f"chain is broken at line {broken.line}: {broken.reason}")
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError("ledger is empty")
    last = json.loads(lines[-1])
    _write_head(path, last["seq"], last["hash"])
    return {"seq": last["seq"], "hash": last["hash"]}


@dataclass(frozen=True)
class Break:
    line: int
    seq: int | None
    reason: str


class Ledger:
    """Append-only. There is deliberately no method to remove or rewrite an entry."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._tail: tuple[int, str] | None = None  # (seq, hash) of the last entry, cached

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def _last(self) -> tuple[int, str]:
        if self._tail is None:
            entries = self.entries()
            self._tail = (entries[-1]["seq"], entries[-1]["hash"]) if entries else (0, GENESIS)
        return self._tail

    def append(
        self, actor: str, action: str, payload: dict[str, Any], ts: str | None = None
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
        entry["hash"] = entry_hash(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(canonical(entry).decode() + "\n")
        self._tail = (entry["seq"], entry["hash"])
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


def verify(path: Path, *, check_head: bool = True) -> Break | None:
    """The first broken link in the chain, or None when the whole chain is intact."""
    if not path.exists():
        return Break(0, None, "ledger file is missing")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return Break(0, None, f"not valid UTF-8: {exc}")
    previous, expected_seq, last_line = GENESIS, 1, 0
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        last_line = number
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            return Break(number, None, f"not valid JSON: {exc}")
        problem = _shape_error(entry)
        if problem:
            seq = entry.get("seq") if isinstance(entry, dict) else None
            return Break(number, seq if isinstance(seq, int) else None, problem)
        seq = entry["seq"]
        if seq != expected_seq:
            return Break(number, seq, f"sequence {seq} where {expected_seq} was expected")
        if entry["prev_hash"] != previous:
            return Break(number, seq, "prev_hash does not match the previous entry's hash")
        if entry["payload_hash"] != sha256(canonical(entry["payload"])):
            return Break(number, seq, "payload does not match payload_hash")
        if entry["hash"] != entry_hash(entry):
            return Break(number, seq, "entry hash does not match its contents")
        previous = entry["hash"]
        expected_seq += 1

    head = head_path(path)
    if check_head and head.exists():
        try:
            recorded = json.loads(head.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return Break(last_line, None, "head file is not valid JSON")
        if (
            not isinstance(recorded, dict)
            or recorded.get("seq") != expected_seq - 1
            or (recorded.get("hash") != previous)
        ):
            return Break(
                last_line,
                expected_seq - 1,
                f"chain ends at seq {expected_seq - 1} but the head records "
                f"{recorded.get('seq') if isinstance(recorded, dict) else '?'}: "
                "entries were removed from the end",
            )
    return None
