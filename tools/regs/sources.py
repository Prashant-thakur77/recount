"""Where the saved regulation text comes from. Shared by the fetcher and the registry builder."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SECTIONS = ("273.8", "273.9", "273.10", "273.17")
API = "https://www.ecfr.gov/api/versioner/v1/full/{date}/title-7.xml?part=273&section={section}"
# Point-in-time reader link, so the page a reader opens shows the same text that was saved.
READER = "https://www.ecfr.gov/on/{date}/title-7/section-{section}"


@contextmanager
def snapshot_lock(out: Path, *, exclusive: bool) -> Iterator[None]:
    """Hold the snapshot lock: shared for readers, exclusive for a refresh and its cleanup.

    A refresh can only delete an old snapshot once no reader holds the shared lock, so a build
    or check never loses the snapshot it resolved. On systems without fcntl this is a no-op.
    """
    try:
        import fcntl
    except ImportError:  # not POSIX: there is no concurrent refresh to guard against here
        yield
        return
    lock_path = out.parent / f".{out.name}.lock"
    try:
        if exclusive:
            out.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a")  # noqa: SIM115 - closed in the finally below
    except OSError:
        if exclusive:
            raise
        # A read-only checkout cannot be refreshed, so a reader there needs no lock.
        yield
        return
    try:
        fcntl.flock(handle, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()
