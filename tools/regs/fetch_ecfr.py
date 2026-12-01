"""Download official eCFR section text into regs/ecfr/ and record checksums.

    python -m tools.regs.fetch_ecfr --date 2026-11-01

The eCFR versioner API serves the text as it stood on the given date. Each file's SHA-256 goes into
regs/ecfr/CHECKSUMS; regs/ecfr/SOURCE.yaml records the URL, eCFR date and retrieval date.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import uuid
import zlib
from pathlib import Path

import yaml

from tools.regs.ecfr import ParseError, index_paragraphs, parse_section
from tools.regs.sources import API, READER, SECTIONS, snapshot_lock

USER_AGENT = "recount-registry-builder"


# One section of 7 CFR 273 is well under 1 MB of XML; anything far larger is not a section.
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
MAX_SECTION_BYTES = 8 * 1024 * 1024


class DownloadTooLarge(ValueError):
    pass


class IncompleteDownload(ValueError):
    pass


def fetch(url: str) -> bytes:
    """Download one section, refusing a response or a decompressed body over the size limits."""
    request = urllib.request.Request(
        url, headers={"Accept-Encoding": "gzip", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        body: bytes = response.read(MAX_DOWNLOAD_BYTES + 1)
        if len(body) > MAX_DOWNLOAD_BYTES:
            raise DownloadTooLarge(f"{url}: response exceeds {MAX_DOWNLOAD_BYTES} bytes")
        if response.headers.get("Content-Encoding") == "gzip":
            body = gunzip_limited(body, MAX_SECTION_BYTES)
    return body


def gunzip_limited(data: bytes, limit: int) -> bytes:
    """Decompress gzip data, refusing output larger than `limit` bytes."""
    decompressor = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    body = decompressor.decompress(data, limit + 1)
    if len(body) > limit or decompressor.unconsumed_tail:
        raise DownloadTooLarge(f"decompressed response exceeds {limit} bytes")
    if not decompressor.eof:
        # The stream ended before its trailer, so its CRC and length were never checked.
        raise IncompleteDownload("gzip response is truncated")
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
    with snapshot_lock(out, exclusive=True):
        return _publish(out, snapshots, files)


def _matches(directory: Path, files: dict[str, bytes]) -> bool:
    """True only if `directory` holds exactly these files with these bytes.

    Any entry that cannot be read as a regular file (a dangling link, a loop, a directory)
    counts as damage, so the caller publishes a fresh copy instead of failing.
    """
    try:
        present = {p.name for p in directory.iterdir()}
        if present != set(files):
            return False
        return all(
            (directory / name).is_file()
            and not (directory / name).is_symlink()
            and (directory / name).read_bytes() == data
            for name, data in files.items()
        )
    except OSError:
        return False


def _publish(out: Path, snapshots: Path, files: dict[str, bytes]) -> Path:
    parent = out.parent
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    target = snapshots / digest.hexdigest()[:16]

    if target.exists() or target.is_symlink():
        intact = target.is_dir() and not target.is_symlink() and _matches(target, files)
        if not intact:
            # Something damaged sits at this snapshot's name, and it may be the live snapshot.
            # Never delete it here: publish the good copy under a fresh name, switch the link,
            # and let the cleanup below remove the damaged one once it is no longer live.
            target = snapshots / f"{target.name}-{uuid.uuid4().hex[:8]}"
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
    previous = Path(os.readlink(out)) if out.is_symlink() else None
    link = parent / f".{out.name}.link-{target.name}"
    link.unlink(missing_ok=True)
    link.symlink_to(Path(SNAPSHOTS_DIR) / target.name, target_is_directory=True)
    os.replace(link, out)

    # Keep the live snapshot and the one it replaced: a reader that resolved the link just
    # before the switch is still reading the previous snapshot. Entries are compared by name and
    # never resolved, so a damaged entry (even a symlink loop) cannot stop the cleanup.
    keep = {target.name, Path(os.readlink(out)).name}
    if previous is not None:
        keep.add(previous.name)
    for old in snapshots.iterdir():
        if old.name in keep:
            continue
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old, ignore_errors=True)
        else:
            old.unlink(missing_ok=True)
    return target


def required_citations(sources_file: Path) -> dict[str, set[str]]:
    """The citations the registry needs from each section, by section number."""
    if not sources_file.is_file():
        return {}
    entries = yaml.safe_load(sources_file.read_text(encoding="utf-8")).get("entries") or []
    needed: dict[str, set[str]] = {}
    for entry in entries:
        citation = str(entry["citation"])
        section = citation.removeprefix("7 CFR ").split("(", 1)[0]
        needed.setdefault(section, set()).add(citation)
    return needed


def validate_section(section: str, data: bytes, required: set[str] | None = None) -> str | None:
    """Return a reason the download is unusable, or None if it parses as the requested section.

    `required` lists citations the registry needs; a download missing any of them is refused.
    """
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
    missing = sorted((required or set()) - set(index_paragraphs(paragraphs)))
    if missing:
        return f"response lacks citations the registry needs: {', '.join(missing)}"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", required=True, help="eCFR point-in-time date, YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=Path("regs/ecfr"))
    args = parser.parse_args(argv)
    dt.date.fromisoformat(args.date)

    retrieved = dt.datetime.now(dt.UTC).date().isoformat()
    needed = required_citations(args.out.parent / "registry.sources.yaml")
    files: dict[str, bytes] = {}
    checksums: list[str] = []
    sources: dict[str, dict[str, str]] = {}
    # Download everything before touching the saved snapshot.
    for section in SECTIONS:
        url = API.format(date=args.date, section=section)
        data = fetch(url)
        problem = validate_section(section, data, needed.get(section))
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
