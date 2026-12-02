"""video/takes_check.py: a voice take made from older words is reported.

The film must never say an old number while showing a new one.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("takes_check", ROOT / "video" / "takes_check.py")
assert spec and spec.loader
takes_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(takes_check)


def _take(tmp: Path, line: dict[str, str], seed: int) -> None:
    """Record a chosen take the way tools/tts_takes.py names and reports it."""
    spoken = line.get("spoken", line["caption"])
    ref = line.get("ref")
    sig = Path(ref).read_bytes()[:4096].hex() if ref else "builtin"
    ref_sha = hashlib.sha256(Path(ref).read_bytes()).hexdigest() if ref else "builtin"
    params = [spoken, seed, 0.6, 0.4, 0.7, False, sig]
    key = hashlib.sha1(json.dumps(params).encode()).hexdigest()[:16]
    report_path = tmp / "report.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    report[line["id"]] = {"take": f"cache/{line['id']}_{key}.wav", "ref_sha256": ref_sha}
    report_path.write_text(json.dumps(report))
    (tmp / f"{line['id']}.wav").write_bytes(b"RIFF")


def test_a_take_made_from_the_current_words_is_current(tmp_path: Path) -> None:
    line = {"id": "n01", "caption": "It paid $216.", "spoken": "two hundred sixteen dollars"}
    _take(tmp_path, line, seed=2)
    assert takes_check.stale([line], tmp_path) == []


def test_a_changed_figure_makes_its_take_stale(tmp_path: Path) -> None:
    old = {"id": "n01", "caption": "It paid $216.", "spoken": "two hundred sixteen dollars"}
    _take(tmp_path, old, seed=0)
    new = {**old, "caption": "It paid $215.", "spoken": "two hundred fifteen dollars"}
    assert takes_check.stale([new], tmp_path) == ["n01"]


def test_a_missing_take_is_stale(tmp_path: Path) -> None:
    line = {"id": "n02", "caption": "Nobody spoke this yet."}
    assert takes_check.stale([line], tmp_path) == ["n02"]


def test_a_replaced_voice_reference_makes_its_takes_stale(tmp_path: Path) -> None:
    ref = tmp_path / "voice.wav"
    ref.write_bytes(b"R" * 5000)
    line = {"id": "n03", "caption": "Same words.", "ref": str(ref)}
    _take(tmp_path, line, seed=1)
    assert takes_check.stale([line], tmp_path) == []
    ref.write_bytes(b"R" * 4096 + b"a different voice after the first 4 KiB")
    assert takes_check.stale([line], tmp_path) == ["n03"]
