"""Invariant: regs/registry.yaml is complete, unique and verbatim from the saved eCFR files."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

from tools.regs.build_registry import (
    ECFR_DIR,
    REQUIRED_FIELDS,
    RegistryError,
    build_entries,
    read_checksums,
    render,
    snapshot_dir,
)
from tools.regs.ecfr import ParseError, index_paragraphs, parse_section
from tools.regs.sources import snapshot_lock
from tools.verify.checks import Violation

NAME = "registry"
REGISTRY = "regs/registry.yaml"
ID_PATTERN = re.compile(r"^REG-273\.\d+(-[A-Za-z0-9]+)+$")


def _v(message: str, path: str = REGISTRY) -> Violation:
    return Violation(NAME, path, 0, message)


def _load(root: Path) -> list[dict[str, Any]] | Violation:
    path = root / REGISTRY
    if not path.is_file():
        return _v("file is missing")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return _v(f"not valid YAML: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return _v("top level must be a mapping with an 'entries' list")
    entries: list[dict[str, Any]] = data["entries"]
    return entries


def check_registry(root: Path) -> list[Violation]:
    """Run the registry checks under the shared snapshot lock."""
    with snapshot_lock(root / "regs" / ECFR_DIR, exclusive=False):
        return _check_registry(root)


def _check_registry(root: Path) -> list[Violation]:
    loaded = _load(root)
    if isinstance(loaded, Violation):
        return [loaded]

    regs = root / "regs"
    violations: list[Violation] = []
    try:
        snapshot = snapshot_dir(regs)
        checksums = read_checksums(snapshot)
    except (OSError, ValueError) as exc:
        return [_v(f"cannot read regs/ecfr/CHECKSUMS: {exc}")]

    parsed: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    for position, entry in enumerate(loaded, start=1):
        if not isinstance(entry, dict):
            violations.append(_v(f"entry {position} is not a mapping"))
            continue
        label = str(entry.get("id") or f"entry {position}")
        missing = [f for f in REQUIRED_FIELDS if not isinstance(entry.get(f), str) or not entry[f]]
        if missing:
            violations.append(_v(f"{label}: missing or empty {', '.join(missing)}"))
            continue

        if entry["id"] in seen:
            violations.append(_v(f"{label}: duplicate id"))
        seen.add(entry["id"])
        if not ID_PATTERN.match(entry["id"]):
            violations.append(_v(f"{label}: id does not match {ID_PATTERN.pattern}"))

        if not entry["source_file"].startswith(f"{ECFR_DIR}/"):
            violations.append(_v(f"{label}: source_file must be under {ECFR_DIR}/"))
            continue
        source = snapshot / Path(entry["source_file"]).name
        if not source.is_file():
            violations.append(_v(f"{label}: source file {entry['source_file']} is missing"))
            continue
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest != entry["source_sha256"]:
            violations.append(_v(f"{label}: source_sha256 does not match {entry['source_file']}"))
        if checksums.get(Path(entry["source_file"]).name) != digest:
            violations.append(_v(f"{label}: {entry['source_file']} does not match CHECKSUMS"))

        if entry["source_file"] not in parsed:
            try:
                _, _, paragraphs = parse_section(source)
            except (ParseError, OSError) as exc:
                violations.append(_v(f"{label}: cannot parse {entry['source_file']}: {exc}"))
                parsed[entry["source_file"]] = {}
                continue
            parsed[entry["source_file"]] = index_paragraphs(paragraphs)
        paragraphs_by_citation = parsed[entry["source_file"]]
        if entry["citation"] not in paragraphs_by_citation:
            violations.append(_v(f"{label}: citation {entry['citation']} does not resolve"))
        elif paragraphs_by_citation[entry["citation"]] != entry["text"]:
            violations.append(_v(f"{label}: text is not verbatim from {entry['source_file']}"))

    if not violations:
        try:
            expected = render(build_entries(regs))
        except (RegistryError, ParseError, OSError, KeyError, yaml.YAMLError) as exc:
            return [_v(f"cannot rebuild registry: {exc}")]
        if (root / REGISTRY).read_text(encoding="utf-8") != expected:
            violations.append(_v("out of date; run python -m tools.regs.build_registry"))
    return violations
