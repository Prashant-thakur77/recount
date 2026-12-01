"""Download the USDA SNAP QC FY2024 public-use file and verify its checksum.

    python -m tools.qc.download        (or: make qc-download)

The zip is fetched to a temporary file, its SHA-256 compared with data/qc/CHECKSUMS, and only
then unpacked into data/qc/raw/ (git-ignored). A mismatch fails and leaves nothing behind.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

URL = "https://snapqcdata.net/sites/default/files/2026-08/qcfy2024_csv.zip"
ROOT = Path(__file__).resolve().parents[2]
CHECKSUMS = ROOT / "data" / "qc" / "CHECKSUMS"
RAW = ROOT / "data" / "qc" / "raw"
CSV_NAME = "qc_pub_fy2024.csv"
MAX_BYTES = 64 * 1024 * 1024


class ChecksumMismatch(ValueError):
    pass


def expected_sha256(name: str = "qcfy2024_csv.zip") -> str:
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        digest, _, file = line.partition("  ")
        if file.strip() == name:
            return digest.strip()
    raise KeyError(f"{name} not listed in {CHECKSUMS}")


def verify_and_unpack(zip_path: Path, raw: Path = RAW, expected: str | None = None) -> Path:
    expected = expected or expected_sha256()
    actual = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    if actual != expected:
        raise ChecksumMismatch(f"SHA-256 {actual} does not match the recorded {expected}")
    raw.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        if CSV_NAME not in archive.namelist():
            raise ValueError(f"{CSV_NAME} missing from the archive")
        target = raw / CSV_NAME
        # Write beside the target, then swap it in: a failure never leaves a partial CSV or
        # destroys a good copy from an earlier run.
        handle, temp_name = tempfile.mkstemp(prefix=".partial-", dir=raw)
        try:
            with archive.open(CSV_NAME) as source, os.fdopen(handle, "wb") as out:
                shutil.copyfileobj(source, out)
            os.replace(temp_name, target)
        except BaseException:
            Path(temp_name).unlink(missing_ok=True)
            raise
    return target


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "qcfy2024_csv.zip"
        request = urllib.request.Request(URL, headers={"User-Agent": "recount-qc-download"})
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            print("download is larger than expected; refusing it", file=sys.stderr)
            return 1
        zip_path.write_bytes(data)
        try:
            csv = verify_and_unpack(zip_path)
        except ChecksumMismatch as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
    print(f"verified and unpacked {csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
