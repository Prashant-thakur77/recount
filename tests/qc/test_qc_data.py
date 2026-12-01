"""The QC download is checksum-gated and the codebook map cites the real codebook."""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import pytest
import yaml
from pypdf import PdfReader

from tools.qc import download

ROOT = Path(__file__).resolve().parents[2]
MAP = yaml.safe_load((ROOT / "data" / "qc" / "codebook_map.yaml").read_text(encoding="utf-8"))
RAW_CSV = ROOT / "data" / "qc" / "raw" / "qc_pub_fy2024.csv"


def _zip(tmp: Path, content: bytes = b"HHLDNO,FSBEN\n1,291\n") -> Path:
    path = tmp / "q.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("qc_pub_fy2024.csv", content)
    return path


def test_checksum_mismatch_unpacks_nothing(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    with pytest.raises(download.ChecksumMismatch):
        download.verify_and_unpack(_zip(tmp_path), raw, expected="0" * 64)
    assert not raw.exists()


def test_matching_checksum_unpacks_the_csv(tmp_path: Path) -> None:
    import hashlib

    path = _zip(tmp_path)
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    csv_path = download.verify_and_unpack(path, tmp_path / "raw", expected=expected)
    assert csv_path.read_bytes() == b"HHLDNO,FSBEN\n1,291\n"


def test_recorded_checksum_is_the_published_file() -> None:
    assert download.expected_sha256() == (
        "b8b29b8593f78aa51c48332c47d2d92fa5bbecf5346570acb45e26f2d9ebd2b5"
    )


def test_every_mapped_title_is_on_its_cited_codebook_page() -> None:
    reader = PdfReader(ROOT / MAP["source"]["codebook"])
    missing = []
    for name, entry in MAP["variables"].items():
        text = reader.pages[entry["page"] - 1].extract_text()
        if f"{name}" not in text or entry["title"] not in text:
            missing.append((name, entry["page"]))
    assert missing == []


HEADER = ROOT / "data" / "qc" / "qc_pub_fy2024.header.csv"


def test_every_mapped_name_is_a_column_of_the_csv() -> None:
    """Runs on every checkout: the committed header line is the published file's first line."""
    header = next(csv.reader(HEADER.open(encoding="utf-8")))
    assert len(header) == 1177
    assert sorted(set(MAP["variables"]) - set(header)) == []


@pytest.mark.skipif(not RAW_CSV.exists(), reason="the full file is checked after make qc-download")
def test_committed_header_is_the_downloaded_file_header() -> None:
    with RAW_CSV.open(encoding="utf-8") as handle:
        assert handle.readline() == HEADER.read_text(encoding="utf-8")


def test_a_failed_unpack_keeps_the_previous_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import shutil as shutil_module

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "qc_pub_fy2024.csv").write_bytes(b"previous good copy")
    path = _zip(tmp_path)

    def broken_copy(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(shutil_module, "copyfileobj", broken_copy)
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(OSError):
        download.verify_and_unpack(path, raw, expected=expected)
    assert (raw / "qc_pub_fy2024.csv").read_bytes() == b"previous good copy"
    assert [p.name for p in raw.iterdir()] == ["qc_pub_fy2024.csv"]
