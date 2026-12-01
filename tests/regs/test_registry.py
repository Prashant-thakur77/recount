"""regs/registry.yaml is verbatim, complete and checked by the `registry` invariant."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.regs.build_registry import REQUIRED_FIELDS, build_entries, render
from tools.regs.ecfr import index_paragraphs, parse_section
from tools.verify.registry_check import check_registry

REPO_ROOT = Path(__file__).resolve().parents[2]
REGS = REPO_ROOT / "regs"


def _registry() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = yaml.safe_load(
        (REGS / "registry.yaml").read_text(encoding="utf-8")
    )["entries"]
    return entries


def test_saved_ecfr_files_match_checksums() -> None:
    for line in (REGS / "ecfr" / "CHECKSUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split()
        assert hashlib.sha256((REGS / "ecfr" / name).read_bytes()).hexdigest() == digest


def test_every_entry_has_every_field() -> None:
    for entry in _registry():
        assert all(isinstance(entry.get(f), str) and entry[f] for f in REQUIRED_FIELDS), entry["id"]


def test_every_text_is_verbatim_from_the_saved_ecfr_file() -> None:
    for entry in _registry():
        _, _, paragraphs = parse_section(REGS / entry["source_file"])
        assert index_paragraphs(paragraphs)[entry["citation"]] == entry["text"], entry["id"]
        raw = (REGS / entry["source_file"]).read_text(encoding="utf-8")
        # The first words after the designations appear in the raw XML, independent of the parser.
        tail = entry["text"].split("\n")[0].split(") ", 1)[-1][:40]
        assert tail.split("<")[0] in raw.replace("<I>", "").replace("</I>", ""), entry["id"]


def test_registry_regenerates_byte_for_byte() -> None:
    assert (REGS / "registry.yaml").read_text(encoding="utf-8") == render(build_entries(REGS))


def test_state_options_are_all_present() -> None:
    ids = {entry["id"] for entry in _registry()}
    assert {"REG-273.10-e-1-ii-A", "REG-273.10-e-1-ii-B"} <= ids
    assert {"REG-273.10-e-2-ii-A-1", "REG-273.10-e-2-ii-A-2"} <= ids


@pytest.mark.parametrize(
    ("citation", "starts_with"),
    [
        ("7 CFR 273.9(d)(2)", "(2) Earned income deduction. Twenty percent"),
        ("7 CFR 273.9(d)(3)", "(3) Excess medical deduction. That portion of medical expenses"),
        ("7 CFR 273.10(e)(2)(ii)(A)(1)", "(1) The State agency shall round the 30 percent"),
        (
            "7 CFR 273.10(e)(2)(ii)(C)",
            "(C) Except during an initial month, all eligible one-person",
        ),
        ("7 CFR 273.17(b)", "(b) Errors discovered by the State agency."),
    ],
)
def test_known_paragraphs(citation: str, starts_with: str) -> None:
    texts = {entry["citation"]: entry["text"] for entry in _registry()}
    assert texts[citation].startswith(starts_with)


# --- the invariant fails on each kind of violation -----------------------------------------


@pytest.fixture
def repo_copy(tmp_path: Path) -> Path:
    shutil.copytree(REGS, tmp_path / "regs")
    return tmp_path


def _edit_registry(root: Path, change: Callable[[list[dict[str, Any]]], None]) -> None:
    path = root / "regs" / "registry.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data["entries"])
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def test_invariant_passes_on_the_real_registry(repo_copy: Path) -> None:
    assert check_registry(repo_copy) == []


def test_missing_file_fails(repo_copy: Path) -> None:
    (repo_copy / "regs" / "registry.yaml").unlink()
    assert [v.message for v in check_registry(repo_copy)] == ["file is missing"]


def test_missing_field_fails(repo_copy: Path) -> None:
    _edit_registry(repo_copy, lambda entries: entries[0].pop("retrieved"))
    assert any("missing or empty retrieved" in v.message for v in check_registry(repo_copy))


def test_duplicate_id_fails(repo_copy: Path) -> None:
    def duplicate(entries: list[dict[str, Any]]) -> None:
        entries[1]["id"] = entries[0]["id"]

    _edit_registry(repo_copy, duplicate)
    assert any("duplicate id" in v.message for v in check_registry(repo_copy))


def test_unresolvable_citation_fails(repo_copy: Path) -> None:
    def bad(entries: list[dict[str, Any]]) -> None:
        entries[0]["citation"] = "7 CFR 273.9(z)(9)"

    _edit_registry(repo_copy, bad)
    assert any("does not resolve" in v.message for v in check_registry(repo_copy))


def test_edited_text_fails(repo_copy: Path) -> None:
    def edit(entries: list[dict[str, Any]]) -> None:
        entry = next(e for e in entries if e["id"] == "REG-273.9-a-1-i")
        assert "130 percent" in entry["text"]
        entry["text"] = entry["text"].replace("130 percent", "120 percent")

    _edit_registry(repo_copy, edit)
    assert any("not verbatim" in v.message for v in check_registry(repo_copy))


def test_tampered_source_file_fails(repo_copy: Path) -> None:
    path = repo_copy / "regs" / "ecfr" / "273.9.xml"
    path.write_bytes(path.read_bytes().replace(b"Twenty percent", b"Thirty percent"))
    messages = [v.message for v in check_registry(repo_copy)]
    assert any("source_sha256 does not match" in m for m in messages)
    assert any("does not match CHECKSUMS" in m for m in messages)


def test_stale_registry_fails(repo_copy: Path) -> None:
    sources = repo_copy / "regs" / "registry.sources.yaml"
    data = yaml.safe_load(sources.read_text(encoding="utf-8"))
    data["entries"][0]["title"] = "Renamed title"
    sources.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert any("out of date" in v.message for v in check_registry(repo_copy))


def test_malformed_xml_is_reported_not_raised(repo_copy: Path) -> None:
    path = repo_copy / "regs" / "ecfr" / "273.17.xml"
    path.write_text("<DIV8 N='273.17'><P>(a) unclosed", encoding="utf-8")
    messages = [v.message for v in check_registry(repo_copy)]
    assert any("malformed XML" in m for m in messages)


def test_links_point_at_the_saved_date() -> None:
    for entry in _registry():
        assert entry["url"].startswith(f"https://www.ecfr.gov/on/{entry['ecfr_date']}/"), entry[
            "id"
        ]


def test_damaged_source_metadata_is_reported_not_raised(repo_copy: Path) -> None:
    (repo_copy / "regs" / "ecfr" / "SOURCE.yaml").write_text("sections: [unclosed\n", "utf-8")
    messages = [v.message for v in check_registry(repo_copy)]
    assert messages and all("cannot rebuild registry" in m for m in messages)


def test_reader_url_must_match_the_snapshot_date(repo_copy: Path) -> None:
    source = repo_copy / "regs" / "ecfr" / "SOURCE.yaml"
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    data["sections"]["273.9"]["reader_url"] = "https://www.ecfr.gov/current/title-7/section-273.9"
    source.write_text(yaml.safe_dump(data, sort_keys=True), encoding="utf-8")
    messages = [v.message for v in check_registry(repo_copy)]
    assert any("URLs do not match ecfr_date" in m for m in messages)


def test_area_rules_and_initial_month_rule_are_citable() -> None:
    ids = {entry["id"] for entry in _registry()}
    assert {"REG-273.9-a-1-ii", "REG-273.9-a-1-iii", "REG-273.9-a-2-ii", "REG-273.9-a-2-iii"} <= ids
    assert {"REG-273.9-d-1-ii", "REG-273.9-d-1-iii", "REG-273.10-e-2-ii-B"} <= ids


@pytest.mark.parametrize("content", ["sections: null\n", "[]\n", "sections:\n  '273.9': 7\n"])
def test_wrongly_shaped_source_metadata_is_reported(repo_copy: Path, content: str) -> None:
    (repo_copy / "regs" / "ecfr" / "SOURCE.yaml").write_text(content, encoding="utf-8")
    messages = [v.message for v in check_registry(repo_copy)]
    assert messages and all("cannot rebuild registry" in m for m in messages)


def test_every_excerpt_line_is_a_whole_paragraph_of_the_raw_xml() -> None:
    """Independent of the parser: read the raw XML with the plain XML library and require
    each line of every excerpt to equal the full text of one <P> element, and the first line to
    open with the citation's last designation."""
    from xml.etree import ElementTree as PlainXml

    paragraphs: dict[str, set[str]] = {}
    for entry in _registry():
        name = entry["source_file"]
        if name not in paragraphs:
            tree = PlainXml.parse(REGS / name)
            paragraphs[name] = {"".join(p.itertext()).strip() for p in tree.iter("P")}
        lines = entry["text"].split("\n")
        for line in lines:
            assert line in paragraphs[name], (entry["id"], line[:60])
        last = "(" + entry["citation"].rsplit("(", 1)[1]
        assert last in lines[0][:300], (entry["id"], last)


@pytest.mark.parametrize(
    "content", ["entries: 5\n", "- a\n", "entries:\n  - id: REG-273.9-x\n", "entries:\n  - 7\n"]
)
def test_malformed_sources_file_is_reported(repo_copy: Path, content: str) -> None:
    (repo_copy / "regs" / "registry.sources.yaml").write_text(content, encoding="utf-8")
    messages = [v.message for v in check_registry(repo_copy)]
    assert any("cannot rebuild registry" in m for m in messages)
