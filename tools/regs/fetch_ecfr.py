"""Download official eCFR section text into regs/ecfr/ and record checksums.

    python -m tools.regs.fetch_ecfr --date 2026-11-01

The eCFR versioner API serves the text as it stood on the given date. Each file's SHA-256 goes into
regs/ecfr/CHECKSUMS; regs/ecfr/SOURCE.yaml records the URL, eCFR date and retrieval date.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

import yaml

from tools.regs.ecfr import ParseError, parse_section
from tools.regs.sources import API, READER, SECTIONS

USER_AGENT = "recount-registry-builder"


def fetch(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept-Encoding": "gzip", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        body: bytes = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


SNAPSHOTS_DIR = "ecfr-snapshots"


def write_snapshot(out: Path, files: dict[str, bytes]) -> Path:
    """Publish a new snapshot and point `out` at it in one atomic step.

    Each snapshot is written, complete, into its own directory under `ecfr-snapshots/`, named
    by the SHA-256 of its contents. `out` is a relative symlink to the current snapshot, and it
    is switched by renaming a new symlink over it, which is atomic on POSIX file systems: a
    reader sees either the old snapshot or the new one, never a missing or mixed directory.
    Snapshots no longer referenced are removed afterwards, never the one `out` points to, and
    refreshes are serialised with a lock file. Returns the snapshot directory.
    """
    parent = out.parent
    snapshots = parent / SNAPSHOTS_DIR
    snapshots.mkdir(parents=True, exist_ok=True)
    # One refresh at a time: a second refresh waits for the first to finish publishing and
    # cleaning up, so neither can delete the snapshot the other has just made live.
    import fcntl  # POSIX only; imported here so verification still imports on other systems

    with open(parent / f".{out.name}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _publish(out, snapshots, files)


def _publish(out: Path, snapshots: Path, files: dict[str, bytes]) -> Path:
    parent = out.parent
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    target = snapshots / digest.hexdigest()[:16]

    if not target.exists():
        staging = Path(tempfile.mkdtemp(prefix=".partial-", dir=snapshots))
        try:
            for name, data in files.items():
                (staging / name).write_bytes(data)
            os.replace(staging, target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    if out.exists() and not out.is_symlink():
        raise FileExistsError(f"{out} is a real directory; expected a symlink to a snapshot")
    previous = out.resolve() if out.exists() else None
    link = parent / f".{out.name}.link-{target.name}"
    link.unlink(missing_ok=True)
    link.symlink_to(Path(SNAPSHOTS_DIR) / target.name, target_is_directory=True)
    os.replace(link, out)

    # Keep the live snapshot and the one it replaced: a reader that resolved the link just
    # before the switch is still reading the previous snapshot. Older ones are removed.
    live = out.resolve()
    keep = {live, target.resolve()} | ({previous} if previous else set())
    for old in snapshots.iterdir():
        if old.resolve() not in keep:
            shutil.rmtree(old, ignore_errors=True)
    return target


def validate_section(section: str, data: bytes) -> str | None:
    """Return a reason the download is unusable, or None if it parses as the requested section."""
    if not data.lstrip().startswith(b"<?xml"):
        return "response is not XML"
    with tempfile.NamedTemporaryFile(suffix=".xml") as handle:
        handle.write(data)
        handle.flush()
        try:
            number, _, paragraphs = parse_section(Path(handle.name))
        except ParseError as exc:
            return f"response does not parse: {exc}"
    if number != section:
        return f"response holds section {number}, not {section}"
    if not paragraphs:
        return "response has no paragraphs"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", required=True, help="eCFR point-in-time date, YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=Path("regs/ecfr"))
    args = parser.parse_args(argv)
    dt.date.fromisoformat(args.date)

    retrieved = dt.datetime.now(dt.UTC).date().isoformat()
    files: dict[str, bytes] = {}
    checksums: list[str] = []
    sources: dict[str, dict[str, str]] = {}
    # Download everything before touching the saved snapshot.
    for section in SECTIONS:
        url = API.format(date=args.date, section=section)
        data = fetch(url)
        problem = validate_section(section, data)
        if problem:
            print(f"{section}: {problem}; snapshot left unchanged", file=sys.stderr)
            return 1
        name = f"{section}.xml"
        files[name] = data
        checksums.append(f"{sha256(data)}  {name}")
        sources[section] = {
            "file": name,
            "api_url": url,
            "reader_url": READER.format(date=args.date, section=section),
            "ecfr_date": args.date,
            "retrieved": retrieved,
        }
        print(f"{section}: {len(data)} bytes, sha256 {sha256(data)}")

    files["CHECKSUMS"] = ("\n".join(checksums) + "\n").encode()
    files["SOURCE.yaml"] = yaml.safe_dump({"sections": sources}, sort_keys=True).encode()
    write_snapshot(args.out, files)
    return 0


if __name__ == "__main__":
    sys.exit(main())
