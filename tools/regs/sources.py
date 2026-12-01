"""Where the saved regulation text comes from. Shared by the fetcher and the registry builder."""

from __future__ import annotations

import os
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

    The lock is taken on the directory that holds the snapshots (`out.parent`) through a
    read-only descriptor, so every reader can take it without write access and no lock file is
    needed. A refresh can only delete an old snapshot once no reader holds the shared lock. On
    systems without fcntl this is a no-op.
    """
    try:
        import fcntl
    except ImportError:  # not POSIX: there is no concurrent refresh to guard against here
        yield
        return
    if exclusive:
        out.parent.mkdir(parents=True, exist_ok=True)
    elif not out.parent.is_dir():
        # Nothing has been published here, so there is no snapshot a refresh could remove;
        # the reader goes on and reports the missing files itself.
        yield
        return
    descriptor = os.open(out.parent, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)
