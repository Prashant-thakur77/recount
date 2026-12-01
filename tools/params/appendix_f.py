"""Parse FY2024 parameters from the SNAP QC FY2024 technical documentation (Appendix F).

    python -m tools.params.appendix_f build   # write engine/params/fy2024.json and the text extract
    python -m tools.params.appendix_f check   # exit 1 if either differs from the PDF

The QC FY2024 records were calculated under FY2024 rules, so E1 needs these values. Tables:
F.1 gross income screen, F.2 net income screen, F.3 deductions, F.5 maximum benefit, F.6 minimum
benefit, and the asset limits stated in Chapter III, Step 17. Nothing is typed by hand.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from tools.params.money import dollars_to_cents

PDF = Path("data/sources/usda/FY-2024-Tech-Doc.pdf")
SOURCE_META = Path("data/sources/usda/SOURCES.json")
OUTPUT = Path("engine/params/fy2024.json")
TEXT = Path("data/sources/usda/FY-2024-Tech-Doc.appendix-f.txt")
SOURCE_ID = "USDA-QC-TECHDOC-FY2024"

_NUMBER = r"\$?[\d,]+(?:\.\d{2})?"


class TechDocParseError(ValueError):
    pass


def _pages(pdf: Path) -> list[list[str]]:
    reader = PdfReader(pdf)
    out = []
    for page in reader.pages:
        lines = [line.strip() for line in page.extract_text().splitlines()]
        out.append([line for line in lines if line])
    return out


def _find(pages: list[list[str]], heading_start: str) -> tuple[int, int]:
    for number, lines in enumerate(pages, start=1):
        for index, line in enumerate(lines):
            if line.startswith(heading_start):
                return number, index
    raise TechDocParseError(f"heading not found: {heading_start!r}")


def _cents(token: str) -> int:
    return dollars_to_cents(token.lstrip("+"))


def _numbers(text: str) -> list[int]:
    return [_cents(t) for t in re.findall(rf"\+?{_NUMBER}(?![\d.,%])", text)]


def _source(meta: dict[str, str], page: int, table: str) -> dict[str, Any]:
    return {
        "source_id": SOURCE_ID,
        "document": meta["document"],
        "table": table,
        "page": page,
        "url": meta["url"],
        "retrieved": meta["retrieved"],
    }


def _table_lines(lines: list[str], start: int) -> list[str]:
    """The lines of the table whose heading is at `start`, up to its 'Source:' note.

    The next table's heading also ends it, so one table's rows are never read as another's.
    """
    out = []
    for line in lines[start + 1 :]:
        if line.startswith(("Source:", "Table ")):
            break
        out.append(line)
    return out


def _size_block(lines: list[str], start: int, columns: int) -> tuple[list[list[int]], list[int]]:
    """Rows '1 a b c' .. '8 ...' then 'Each additional person +x +y +z', one after another, in
    the table whose heading is at `start`."""
    rows: list[list[int]] = []
    increments: list[int] | None = None
    for line in _table_lines(lines, start):
        match = re.match(r"^([1-8]) (.+)$", line)
        if match and len(rows) < 8:
            if int(match.group(1)) != len(rows) + 1:
                raise TechDocParseError(f"expected size {len(rows) + 1}, got {line!r}")
            values = _numbers(match.group(2))
            if len(values) != columns:
                raise TechDocParseError(f"row {line!r} does not have {columns} values")
            rows.append(values)
            continue
        if len(rows) == 8 and line.startswith("Each additional person"):
            increments = _numbers(line)
            break
        if rows:
            raise TechDocParseError(f"size rows interrupted by {line!r}")
    if len(rows) != 8 or increments is None or len(increments) != columns:
        raise TechDocParseError(f"size table after line {start} is incomplete")
    by_column = [[rows[size][c] for size in range(8)] for c in range(columns)]
    return by_column, increments


def income_table(pages: list[list[str]], meta: dict[str, str], heading: str) -> dict[str, Any]:
    page, start = _find(pages, heading)
    lines = pages[page - 1]
    if "Guam, and the Virgin Islands Alaska Hawaii" not in " ".join(lines[start : start + 6]):
        raise TechDocParseError(f"{heading}: column header not recognised")
    columns, increments = _size_block(lines, start, 3)
    shared = "Contiguous United States, Guam, and the Virgin Islands"
    spec = (
        ("contiguous", 0, shared),
        ("guam", 0, shared),
        ("virgin_islands", 0, shared),
        ("alaska", 1, "Alaska"),
        ("hawaii", 2, "Hawaii"),
    )
    return {
        "source": _source(meta, page, heading.rstrip(".")),
        "areas": {
            area: {
                "printed_column": printed,
                "by_size": columns[i],
                "each_additional": increments[i],
            }
            for area, i, printed in spec
        },
    }


ALLOTMENT_AREAS = (
    "contiguous",
    "alaska_urban",
    "alaska_rural_1",
    "alaska_rural_2",
    "hawaii",
    "guam",
    "virgin_islands",
)


def allotments(pages: list[list[str]], meta: dict[str, str]) -> dict[str, Any]:
    heading = "Table F.5. Maximum monthly SNAP benefit, FY 2024"
    page, start = _find(pages, heading)
    columns, increments = _size_block(pages[page - 1], start, len(ALLOTMENT_AREAS))
    return {
        area: {
            "source": _source(meta, page, heading),
            "by_size": columns[i],
            "each_additional": increments[i],
            # FY2024 tables print no cap for large households: each person adds the increment.
            "each_additional_through_size": None,
            "size_18_and_over": None,
        }
        for i, area in enumerate(ALLOTMENT_AREAS)
    }


def minimum(pages: list[list[str]], meta: dict[str, str]) -> dict[str, Any]:
    heading = "Table F.6. Minimum monthly SNAP benefit, FY 2024"
    page, start = _find(pages, heading)
    lines = pages[page - 1]
    row = next((x for x in _table_lines(lines, start) if x.startswith("1 to 2 people")), None)
    if row is None:
        raise TechDocParseError("F.6 row '1 to 2 people' not found")
    values = _numbers(row.removeprefix("1 to 2 people"))
    if len(values) != len(ALLOTMENT_AREAS):
        raise TechDocParseError(f"F.6 row has {len(values)} values: {row!r}")
    return {
        "source": _source(meta, page, heading),
        "max_unit_size": 2,
        "areas": dict(zip(ALLOTMENT_AREAS, values, strict=True)),
        "note": "Table F.6 prints the minimum for '1 to 2 people'.",
    }


DEDUCTION_AREAS = ("contiguous", "alaska", "hawaii", "guam", "virgin_islands")


def deductions(pages: list[list[str]], meta: dict[str, str]) -> dict[str, Any]:
    heading = "Table F.3. Deduction amounts, FY 2024"
    page, start = _find(pages, heading)
    lines = _table_lines(pages[page - 1], start)

    def row(prefix: str) -> list[int]:
        line = next((x for x in lines if x.startswith(prefix)), None)
        if line is None:
            raise TechDocParseError(f"F.3 row {prefix!r} not found")
        values = _numbers(line.removeprefix(prefix))
        if len(values) != len(DEDUCTION_AREAS):
            raise TechDocParseError(f"F.3 row {prefix!r} has {len(values)} values")
        return values

    sizes = [
        row(p) for p in ("1 to 2 people", "3 people", "4 people", "5 people", "6 or more people")
    ]
    cap = row("(dollars) ")
    homeless = row("Homeless household shelter deduction (dollars)a")
    source = _source(meta, page, heading)
    return {
        "standard_deduction": {
            "source": source,
            "applies_from_size_6": "the size-6 amount applies to every larger household",
            "areas": {
                area: {
                    "by_size": [
                        sizes[0][i],
                        sizes[0][i],
                        sizes[1][i],
                        sizes[2][i],
                        sizes[3][i],
                        sizes[4][i],
                    ]
                }
                for i, area in enumerate(DEDUCTION_AREAS)
            },
        },
        "excess_shelter_cap": {
            "source": source,
            "areas": dict(zip(DEDUCTION_AREAS, cap, strict=True)),
        },
        "homeless_shelter_deduction": {
            "source": source,
            "areas": dict(zip(DEDUCTION_AREAS, homeless, strict=True)),
        },
    }


def assets(pages: list[list[str]], meta: dict[str, str]) -> dict[str, Any]:
    for number, lines in enumerate(pages, start=1):
        text = " ".join(lines)
        match = re.search(
            r"total countable assets of \$([\d,]+) or less\. Units with an elderly member or an "
            r"individual with a disability are allowed up to \$([\d,]+) in countable assets",
            text,
        )
        if match:
            return {
                "source": _source(meta, number, "Chapter III, Step 17. Determine eligibility"),
                "general": dollars_to_cents(match.group(1)),
                "elderly_or_disabled_member": dollars_to_cents(match.group(2)),
            }
    raise TechDocParseError("asset limits sentence not found")


def build(pdf: Path = PDF, meta_path: Path = SOURCE_META) -> dict[str, Any]:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))[SOURCE_ID]
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if digest != meta["sha256"]:
        raise TechDocParseError(f"{pdf} SHA-256 {digest} does not match {meta_path}")
    pages = _pages(pdf)
    return {
        "schema_version": 1,
        "fiscal_year": 2024,
        "effective_from": "2023-10-01",
        "effective_to": "2024-09-30",
        "money_unit": "cents",
        "sources": {SOURCE_ID: {**meta, "file": pdf.as_posix()}},
        "income_limits": {
            "net_100_percent": income_table(
                pages, meta, "Table F.2. SNAP net income screen, FY 2024"
            ),
            "gross_130_percent": income_table(
                pages, meta, "Table F.1. SNAP gross income screen, FY 2024"
            ),
            "gross_165_percent_separate_elderly_disabled": None,
        },
        "max_allotment": allotments(pages, meta),
        "minimum_benefit": minimum(pages, meta),
        **deductions(pages, meta),
        "asset_limits": assets(pages, meta),
    }


def appendix_text(pdf: Path = PDF) -> str:
    """Appendix F's parameter pages and the asset-limit page, as extracted, for readers."""
    pages = _pages(pdf)
    keep = [
        n
        for n, lines in enumerate(pages, start=1)
        if any(line.startswith(("Table F.1.", "Table F.3.", "Table F.5.")) for line in lines)
        or "total countable assets of $2,750 or less." in " ".join(lines)
    ]
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    parts = [f"Pages extracted from {pdf.name} (SHA-256 {digest}) by tools/params/appendix_f.py."]
    for n in keep:
        parts.append(f"=== pdf page {n} ===")
        parts.extend(pages[n - 1])
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build FY2024 parameters from Appendix F.")
    parser.add_argument("command", choices=("build", "check"))
    args = parser.parse_args(argv)
    outputs = {
        OUTPUT: json.dumps(build(), indent=2, ensure_ascii=False) + "\n",
        TEXT: appendix_text(),
    }
    if args.command == "check":
        stale = [p for p, c in outputs.items() if not p.exists() or p.read_text("utf-8") != c]
        for path in stale:
            print(f"{path} differs from the technical documentation")
        if not stale:
            print("FY2024 parameters match the technical documentation")
        return 1 if stale else 0
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
