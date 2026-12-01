"""Refreshing the eCFR snapshot never leaves a mix of old and new files."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path

import pytest

from tools.regs import fetch_ecfr


def test_snapshot_is_published_by_switching_a_symlink(tmp_path: Path) -> None:
    out = tmp_path / "ecfr"
    first = fetch_ecfr.write_snapshot(out, {"a.xml": b"old a", "CHECKSUMS": b"old sums"})
    assert out.is_symlink() and (out / "a.xml").read_bytes() == b"old a"
    second = fetch_ecfr.write_snapshot(out, {"a.xml": b"new a", "CHECKSUMS": b"new sums"})
    assert out.resolve() == second.resolve() and (out / "CHECKSUMS").read_bytes() == b"new sums"
    assert first.exists(), "the snapshot just replaced is kept for readers still using it"
    third = fetch_ecfr.write_snapshot(out, {"a.xml": b"third", "CHECKSUMS": b"third"})
    assert not first.exists() and second.exists() and third.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == [".ecfr.lock", "ecfr", "ecfr-snapshots"]


def test_failed_write_leaves_current_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"a.xml": b"old a", "CHECKSUMS": b"old sums"})
    real_write = Path.write_bytes

    def failing_write(self: Path, data: bytes) -> int:
        if self.name == "CHECKSUMS":
            raise OSError("disk full")
        return real_write(self, data)

    monkeypatch.setattr(Path, "write_bytes", failing_write)
    with pytest.raises(OSError):
        fetch_ecfr.write_snapshot(out, {"a.xml": b"new a", "CHECKSUMS": b"new sums"})
    monkeypatch.undo()
    assert (out / "a.xml").read_bytes() == b"old a"
    assert (out / "CHECKSUMS").read_bytes() == b"old sums"
    assert len(list((tmp_path / "ecfr-snapshots").iterdir())) == 1


def test_failed_switch_leaves_current_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"a.xml": b"old a"})
    real_replace = os.replace

    def failing_replace(src: str | Path, dst: str | Path) -> None:
        if Path(dst) == out:
            raise OSError("rename failed")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError):
        fetch_ecfr.write_snapshot(out, {"a.xml": b"new a"})
    monkeypatch.undo()
    assert (out / "a.xml").read_bytes() == b"old a"


def test_out_is_never_missing_during_a_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"a.xml": b"old a"})
    seen: list[bool] = []
    real_replace = os.replace

    def watching_replace(src: str | Path, dst: str | Path) -> None:
        seen.append((out / "a.xml").exists())
        real_replace(src, dst)
        seen.append((out / "a.xml").exists())

    monkeypatch.setattr(os, "replace", watching_replace)
    fetch_ecfr.write_snapshot(out, {"a.xml": b"new a"})
    monkeypatch.undo()
    assert seen and all(seen)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"<html>blocked</html>", "not XML"),
        (b"<?xml version='1.0'?><DIV8 N='273.9'><P>(a) unclosed", "does not parse"),
        (
            b"<?xml version='1.0'?><DIV8 N='273.10'><HEAD>x</HEAD><P>(a) Text.</P></DIV8>",
            "holds section 273.10",
        ),
        (b"<?xml version='1.0'?><DIV8 N='273.9'><HEAD>x</HEAD></DIV8>", "no paragraphs"),
    ],
)
def test_unusable_download_is_rejected(body: bytes, reason: str) -> None:
    problem = fetch_ecfr.validate_section("273.9", body)
    assert problem is not None and reason in problem


def test_non_xml_response_leaves_snapshot_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"273.9.xml": b"old"})
    good = b"<?xml version='1.0'?><DIV8 N='273.9'><HEAD>x</HEAD><P>(a) Text.</P></DIV8>"
    responses = iter([good, b"<html>blocked</html>"])
    monkeypatch.setattr(fetch_ecfr, "fetch", lambda url: next(responses))
    assert fetch_ecfr.main(["--date", "2026-11-01", "--out", str(out)]) == 1
    assert (out / "273.9.xml").read_bytes() == b"old"


def test_cleanup_never_removes_the_live_snapshot(tmp_path: Path) -> None:
    out = tmp_path / "ecfr"
    first = fetch_ecfr.write_snapshot(out, {"a.xml": b"a"})
    # Simulate an overlapping refresh that made another snapshot live meanwhile.
    second = fetch_ecfr._publish(out, tmp_path / "ecfr-snapshots", {"a.xml": b"b"})
    out.unlink()
    out.symlink_to(Path("ecfr-snapshots") / first.name, target_is_directory=True)
    fetch_ecfr._publish(out, tmp_path / "ecfr-snapshots", {"a.xml": b"b"})
    assert second.exists()
    assert (out / "a.xml").read_bytes() == b"b"


def test_refreshes_take_an_exclusive_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(fcntl, "flock", lambda fd, op: calls.append(op))
    fetch_ecfr.write_snapshot(tmp_path / "ecfr", {"a.xml": b"a"})
    assert calls == [fcntl.LOCK_EX]


def test_verification_modules_do_not_import_posix_only_modules() -> None:
    import subprocess
    import sys

    code = (
        "import sys; sys.modules['fcntl'] = None; "
        "import tools.verify.suite, tools.regs.build_registry; print('ok')"
    )
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert result.stdout.strip() == "ok", result.stderr


def test_reader_that_resolved_before_a_switch_keeps_its_snapshot(tmp_path: Path) -> None:
    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"a.xml": b"old a", "CHECKSUMS": b"old"})
    resolved = out.resolve()  # a reader resolves the link ...
    fetch_ecfr.write_snapshot(out, {"a.xml": b"new a", "CHECKSUMS": b"new"})  # ... a refresh runs
    assert (resolved / "a.xml").read_bytes() == b"old a"
    assert (resolved / "CHECKSUMS").read_bytes() == b"old"
