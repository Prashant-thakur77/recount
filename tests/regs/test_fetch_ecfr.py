"""Refreshing the eCFR snapshot never leaves a mix of old and new files."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.regs import fetch_ecfr


def test_snapshot_replaces_all_files(tmp_path: Path) -> None:
    fetch_ecfr.write_snapshot(tmp_path, {"a.xml": b"new a", "CHECKSUMS": b"new sums"})
    assert (tmp_path / "a.xml").read_bytes() == b"new a"
    assert (tmp_path / "CHECKSUMS").read_bytes() == b"new sums"
    assert not list(tmp_path.glob(".*.partial"))


def test_failed_staging_keeps_old_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a.xml").write_bytes(b"old a")
    (tmp_path / "CHECKSUMS").write_bytes(b"old sums")
    real_write = Path.write_bytes

    def failing_write(self: Path, data: bytes) -> int:
        if self.name == ".CHECKSUMS.partial":
            raise OSError("disk full")
        return real_write(self, data)

    monkeypatch.setattr(Path, "write_bytes", failing_write)
    with pytest.raises(OSError):
        fetch_ecfr.write_snapshot(tmp_path, {"a.xml": b"new a", "CHECKSUMS": b"new sums"})
    monkeypatch.undo()
    assert (tmp_path / "a.xml").read_bytes() == b"old a"
    assert (tmp_path / "CHECKSUMS").read_bytes() == b"old sums"
    assert not list(tmp_path.glob(".*.partial"))


def test_non_xml_response_leaves_snapshot_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "273.9.xml").write_bytes(b"old")
    responses = iter([b"<?xml version='1.0'?><DIV8/>", b"<html>blocked</html>"])
    monkeypatch.setattr(fetch_ecfr, "fetch", lambda url: next(responses))
    assert fetch_ecfr.main(["--date", "2026-11-01", "--out", str(tmp_path)]) == 1
    assert (tmp_path / "273.9.xml").read_bytes() == b"old"
