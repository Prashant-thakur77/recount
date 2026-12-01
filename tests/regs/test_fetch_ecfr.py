"""Refreshing the eCFR snapshot never leaves a mix of old and new files."""

from __future__ import annotations

import fcntl
import os
import shutil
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
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ecfr", "ecfr-snapshots"]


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
    assert calls == [fcntl.LOCK_EX, fcntl.LOCK_UN]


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


def test_readers_take_a_shared_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.regs.build_registry import REGS_DIR, build_entries

    calls: list[int] = []
    real = fcntl.flock

    def recording_flock(fd: object, op: int) -> None:
        calls.append(op)
        real(fd, op)  # type: ignore[arg-type]

    monkeypatch.setattr(fcntl, "flock", recording_flock)
    root = Path(__file__).resolve().parents[2]
    build_entries(root / REGS_DIR)
    assert calls[0] == fcntl.LOCK_SH


def test_refresh_waits_for_a_reader(tmp_path: Path) -> None:
    import threading
    import time

    from tools.regs.sources import snapshot_lock

    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"a.xml": b"a"})
    published = threading.Event()

    def refresh() -> None:
        fetch_ecfr.write_snapshot(out, {"a.xml": b"b"})
        published.set()

    with snapshot_lock(out, exclusive=False):
        worker = threading.Thread(target=refresh)
        worker.start()
        time.sleep(0.3)
        assert not published.is_set(), "the refresh must wait while a reader holds the lock"
        assert (out / "a.xml").read_bytes() == b"a"
    worker.join(timeout=5)
    assert published.is_set() and (out / "a.xml").read_bytes() == b"b"


def test_download_missing_a_needed_citation_is_rejected() -> None:
    body = (
        b"<?xml version='1.0'?><DIV8 N='273.8'><HEAD>x</HEAD><P>(a) <I>Only.</I> Text.</P></DIV8>"
    )
    problem = fetch_ecfr.validate_section("273.8", body, {"7 CFR 273.8(a)", "7 CFR 273.8(b)"})
    assert problem is not None and "7 CFR 273.8(b)" in problem


def test_required_citations_come_from_the_registry_sources() -> None:
    root = Path(__file__).resolve().parents[2]
    needed = fetch_ecfr.required_citations(root / "regs" / "registry.sources.yaml")
    assert "7 CFR 273.8(b)" in needed["273.8"]
    assert "7 CFR 273.10(e)(2)(ii)(A)(1)" in needed["273.10"]


def test_damaged_snapshot_is_rewritten_on_refetch(tmp_path: Path) -> None:
    out = tmp_path / "ecfr"
    target = fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    (target / "a.xml").write_bytes(b"damaged")
    again = fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    assert again != target, "the repaired copy is published under a fresh name"
    assert (out / "a.xml").read_bytes() == b"good"


def test_oversized_gzip_is_refused() -> None:
    import gzip

    bomb = gzip.compress(b"\0" * (2 * 1024 * 1024))
    with pytest.raises(fetch_ecfr.DownloadTooLarge):
        fetch_ecfr.gunzip_limited(bomb, 1024 * 1024)
    assert fetch_ecfr.gunzip_limited(gzip.compress(b"<?xml?>"), 1024) == b"<?xml?>"


def test_reader_on_a_read_only_checkout_still_takes_the_shared_lock(tmp_path: Path) -> None:
    from tools.regs.sources import snapshot_lock

    out = tmp_path / "ro" / "ecfr"
    out.parent.mkdir()
    out.parent.chmod(0o555)
    calls: list[int] = []
    real = fcntl.flock

    def recording_flock(fd: int, op: int) -> None:
        calls.append(op)
        real(fd, op)

    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(fcntl, "flock", recording_flock)
            with snapshot_lock(out, exclusive=False):
                pass
    finally:
        out.parent.chmod(0o755)
    assert calls[0] == fcntl.LOCK_SH


def test_truncated_gzip_is_refused() -> None:
    import gzip

    whole = gzip.compress(b"<?xml version='1.0'?><DIV8 N='273.9'/>" * 50)
    with pytest.raises(fetch_ecfr.IncompleteDownload):
        fetch_ecfr.gunzip_limited(whole[:-12], 1024 * 1024)


def test_a_file_where_the_snapshot_directory_belongs_is_replaced(tmp_path: Path) -> None:
    out = tmp_path / "ecfr"
    target = fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    shutil.rmtree(target)
    target.write_bytes(b"not a directory")
    again = fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    assert again.is_dir() and (out / "a.xml").read_bytes() == b"good"


def test_repair_never_deletes_the_live_snapshot_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "ecfr"
    target = fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    (target / "a.xml").write_bytes(b"damaged")
    monkeypatch.setattr(os, "replace", lambda src, dst: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(OSError):
        fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    monkeypatch.undo()
    assert (out / "a.xml").read_bytes() == b"damaged", "the live link still resolves"


def test_a_symlink_loop_in_snapshots_does_not_stop_refreshes(tmp_path: Path) -> None:
    out = tmp_path / "ecfr"
    fetch_ecfr.write_snapshot(out, {"a.xml": b"one"})
    loop = tmp_path / "ecfr-snapshots" / "loop"
    loop.symlink_to(loop)
    fetch_ecfr.write_snapshot(out, {"a.xml": b"two"})
    fetch_ecfr.write_snapshot(out, {"a.xml": b"three"})
    assert (out / "a.xml").read_bytes() == b"three"
    assert not loop.is_symlink()


def test_registry_build_holds_the_lock_until_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools.regs import build_registry

    regs = tmp_path / "regs"
    shutil.copytree(Path(__file__).resolve().parents[2] / "regs", regs, symlinks=True)
    events: list[str] = []
    real_flock = fcntl.flock
    real_write = Path.write_text

    def flock(fd: int, op: int) -> None:
        events.append("unlock" if op == fcntl.LOCK_UN else "lock")
        real_flock(fd, op)

    def write_text(self: Path, data: str, *args: object, **kwargs: object) -> int:
        if self.name == "registry.yaml":
            events.append("write")
        return real_write(self, data, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(fcntl, "flock", flock)
    monkeypatch.setattr(Path, "write_text", write_text)
    assert build_registry.main(["--regs-dir", str(regs)]) == 0
    assert events.index("write") < max(i for i, e in enumerate(events) if e == "unlock")
    assert events[0] == "lock"


@pytest.mark.parametrize("damage", ["dangling", "loop", "directory"])
def test_unreadable_entries_count_as_damage(tmp_path: Path, damage: str) -> None:
    out = tmp_path / "ecfr"
    target = fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    entry = target / "a.xml"
    entry.unlink()
    if damage == "dangling":
        entry.symlink_to(target / "missing.xml")
    elif damage == "loop":
        entry.symlink_to(entry)
    else:
        entry.mkdir()
    fetch_ecfr.write_snapshot(out, {"a.xml": b"good"})
    assert (out / "a.xml").read_bytes() == b"good"
