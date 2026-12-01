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
import sys
import urllib.request
from pathlib import Path

import yaml

SECTIONS = ("273.9", "273.10", "273.17")
API = "https://www.ecfr.gov/api/versioner/v1/full/{date}/title-7.xml?part=273&section={section}"
# Point-in-time reader link, so the page a reader opens shows the same text that was saved.
READER = "https://www.ecfr.gov/on/{date}/title-7/section-{section}"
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


def write_snapshot(out: Path, files: dict[str, bytes]) -> None:
    """Write every file of a snapshot, replacing the old ones only once all are staged.

    Each file is first written next to its target and then moved into place with os.replace,
    so a failed download or write never leaves a mix of old and new regulation text.
    """
    out.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[Path, Path]] = []
    try:
        for name, data in files.items():
            target = out / name
            temp = out / f".{name}.partial"
            temp.write_bytes(data)
            staged.append((temp, target))
    except OSError:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)
        raise
    for temp, target in staged:
        os.replace(temp, target)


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
        if not data.lstrip().startswith(b"<?xml"):
            print(f"{section}: response is not XML; snapshot left unchanged", file=sys.stderr)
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
