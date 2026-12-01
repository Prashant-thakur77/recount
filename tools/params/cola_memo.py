"""Parse a USDA SNAP cost-of-living adjustment memo into an engine parameter file.

    python -m tools.params.cola_memo build   # write engine/params/fy2027.json
    python -m tools.params.cola_memo check   # exit 1 if the file differs from the memo

Every number is read from the memo's own table rows; nothing is typed by hand. The parser fails
loudly if a table is missing, a row is missing, or a row has the wrong number of columns.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from tools.params.money import dollars_to_cents

MEMO = Path("data/sources/usda/fna.snap-cola2027.pdf")
SOURCE_META = Path("data/sources/usda/SOURCES.json")
OUTPUT = Path("engine/params/fy2027.json")
MEMO_TEXT = Path("data/sources/usda/fna.snap-cola2027.txt")
SOURCE_ID = "USDA-COLA-FY2027"

# A whole amount token: "$1,330" or "$205.66", never a prefix such as "$205" of "$205.6".
_AMOUNT = r"\$[\d,]+(?:\.\d{2})?(?![\d.,])"


# Lines a table heading may span before its first data row (title, subtitle, column header).
HEADER_LINES = 4


class MemoParseError(ValueError):
    pass


@dataclass(frozen=True)
class Page:
    number: int
    lines: list[str]
    document: dict[str, str]


def read_pages(pdf: Path, document: dict[str, str]) -> list[Page]:
    reader = PdfReader(pdf)
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        lines = [line.strip() for line in page.extract_text().splitlines()]
        pages.append(Page(number, [line for line in lines if line], document))
    return pages


def _find(pages: list[Page], heading: str) -> tuple[Page, int]:
    for page in pages:
        for index, line in enumerate(page.lines):
            if line == heading:
                return page, index
    raise MemoParseError(f"heading not found: {heading!r}")


def _amounts(text: str) -> list[int]:
    return [dollars_to_cents(a) for a in re.findall(_AMOUNT, text)]


def _source(page: Page, table: str) -> dict[str, Any]:
    """A table's citation: document, table title, page, URL and retrieval date."""
    return {
        "source_id": SOURCE_ID,
        "document": page.document["document"],
        "table": table,
        "page": page.number,
        "url": page.document["url"],
        "retrieved": page.document["retrieved"],
    }


def _size_rows(page: Page, start: int, columns: int) -> tuple[list[list[int]], int]:
    """The eight consecutive rows '1 $a ...' to '8 ...' that follow `start`.

    The first row must be size 1 and the next seven lines must be sizes 2 to 8 in order, so a
    missing row fails instead of borrowing a row from the next table on the page.
    """
    row = re.compile(rf"^([1-8]) ((?:{_AMOUNT} ?)+)$")
    # The size-1 row must sit within the table's own header (at most HEADER_LINES lines below
    # the heading), so a table whose first row is missing never borrows the next table's rows.
    window = range(start + 1, min(start + 1 + HEADER_LINES, len(page.lines)))
    first = next((i for i in window if (m := row.match(page.lines[i])) and m[1] == "1"), None)
    if first is None:
        raise MemoParseError(f"page {page.number}: no size-1 row under the heading at line {start}")
    values: list[list[int]] = []
    for size in range(1, 9):
        index = first + size - 1
        match = row.match(page.lines[index]) if index < len(page.lines) else None
        if match is None or int(match[1]) != size:
            raise MemoParseError(
                f"page {page.number}: expected the size-{size} row at line {index}"
            )
        amounts = _amounts(match[2])
        if len(amounts) != columns:
            raise MemoParseError(f"page {page.number}: size-{size} row has {len(amounts)} amounts")
        values.append(amounts)
    return [[values[s][c] for s in range(8)] for c in range(columns)], first + 8


def income_table(pages: list[Page], heading: str, title: str) -> dict[str, Any]:
    page, start = _find(pages, heading)
    columns, index = _size_rows(page, start, 3)
    increments: list[int] | None = None
    for line in page.lines[index : index + 3]:
        if line.startswith("member"):
            increments = _amounts(line)
    if increments is None or len(increments) != 3:
        raise MemoParseError(f"{title}: 'Each additional member' row not found")
    # The memo prints one shared column headed "48 States, D.C., Guam, Virgin Islands". Each area
    # still gets its own entry so every table is keyed by the same area names; `printed_column`
    # records which printed column the values were read from.
    shared = "48 States, D.C., Guam, Virgin Islands"
    columns_by_area = (
        ("contiguous", 0, shared),
        ("guam", 0, shared),
        ("virgin_islands", 0, shared),
        ("alaska", 1, "Alaska"),
        ("hawaii", 2, "Hawaii"),
    )
    return {
        "source": _source(page, title),
        "areas": {
            area: {
                "printed_column": printed,
                "by_size": columns[column],
                "each_additional": increments[column],
            }
            for area, column, printed in columns_by_area
        },
    }


# Each printed allotment table and its columns, as (area key, printed column heading).
ALLOTMENT_TABLES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("Maximum SNAP Allotments for 48 States and D.C.", (("contiguous", "48 States and D.C."),)),
    ("Maximum SNAP Allotments for Guam", (("guam", "Guam"),)),
    ("Maximum SNAP Allotments for U.S. Virgin Islands", (("virgin_islands", "Virgin Islands"),)),
    (
        "Maximum SNAP Allotments for Alaska",
        (
            ("alaska_urban", "Alaska (Urban)"),
            ("alaska_rural_1", "Alaska (Rural 1)"),
            ("alaska_rural_2", "Alaska (Rural 2)"),
        ),
    ),
    ("Maximum SNAP Allotments for Hawaii", (("hawaii", "Hawaii"),)),
)


def allotment_table(
    pages: list[Page], heading: str, columns_spec: tuple[tuple[str, str], ...]
) -> dict[str, Any]:
    page, start = _find(pages, heading)
    expected_header = "Household Size " + " ".join(label for _, label in columns_spec)
    if page.lines[start + 1] != expected_header:
        raise MemoParseError(
            f"{heading}: column header {page.lines[start + 1]!r} is not {expected_header!r}"
        )
    areas = tuple(area for area, _ in columns_spec)
    columns, index = _size_rows(page, start, len(areas))
    increments = caps = None
    through_size = cap_from_size = None
    for line in page.lines[index : index + 4]:
        increment_row = re.match(r"^9-(\d+) ", line)
        cap_row = re.match(r"^(\d+)\+ ", line)
        if increment_row:
            through_size = int(increment_row.group(1))
            increments = _amounts(line)
        elif cap_row:
            cap_from_size = int(cap_row.group(1))
            caps = _amounts(line)
    if not increments or not caps or len(increments) != len(areas) or len(caps) != len(areas):
        raise MemoParseError(f"{heading}: per-person or large-household row not found")
    if through_size is None or cap_from_size != through_size + 1:
        raise MemoParseError(f"{heading}: rows 9-{through_size} and {cap_from_size}+ do not join")
    return {
        area: {
            "source": _source(page, heading),
            "by_size": columns[i],
            "each_additional": increments[i],
            "each_additional_through_size": through_size,
            "size_18_and_over": caps[i],
        }
        for i, area in enumerate(areas)
    }


def minimum_benefit(pages: list[Page]) -> dict[str, Any]:
    page, start = _find(pages, "MINIMUM SNAP ALLOTMENTS")
    header = " ".join(page.lines[start : start + 8])
    order = (
        ("48 States and D.C.", "contiguous"),
        ("Guam", "guam"),
        ("U.S. Virgin Islands", "virgin_islands"),
        ("Alaska (Urban)", "alaska_urban"),
        ("Alaska (Rural 1)", "alaska_rural_1"),
        ("Alaska (Rural 2)", "alaska_rural_2"),
        ("Hawaii", "hawaii"),
    )
    # The column labels must appear in exactly this order, or the amounts would be mis-assigned.
    cursor = 0
    for label, _ in order:
        found = header.find(label, cursor)
        if found == -1:
            raise MemoParseError(f"minimum benefit column {label!r} not found in order: {header!r}")
        cursor = found + len(label)
    row_label = re.compile(r"^1 ?[\u2013-] ?(\d+) ")
    row = next((line for line in page.lines[start:] if row_label.match(line)), None)
    label_match = row_label.match(row) if row else None
    if row is None or label_match is None:
        raise MemoParseError("minimum benefit row '1 - n' not found")
    max_unit_size = int(label_match.group(1))
    values = _amounts(row)
    if len(values) != len(order):
        raise MemoParseError(f"minimum benefit row has {len(values)} amounts: {row!r}")
    return {
        "source": _source(page, "Minimum SNAP Allotments"),
        "max_unit_size": max_unit_size,
        "areas": {area: values[i] for i, (_, area) in enumerate(order)},
        "note": (
            "Use the table value. Do not derive it from the rounded maximum allotment: for the "
            "48 States and D.C., 8 percent of $306 rounds to $24, while the memo sets $25."
        ),
    }


_DEDUCTION_AREAS = (
    ("48 States and", "contiguous"),
    ("Alaska", "alaska"),
    ("Hawaii", "hawaii"),
    ("Guam", "guam"),
    ("Virgin Islands", "virgin_islands"),
)


def _area_rows(page: Page, start: int, stop_heading: str | None) -> dict[str, list[int]]:
    rows: dict[str, list[int]] = {}
    lines = page.lines[start:]
    for index, line in enumerate(lines):
        if stop_heading and line == stop_heading:
            break
        for label, area in _DEDUCTION_AREAS:
            if line.startswith(label) and area not in rows:
                text = line
                if label == "48 States and" and not re.search(_AMOUNT, line):
                    # The memo splits this label over two lines: "48 States and" / "D.C. $...".
                    following = lines[index + 1] if index + 1 < len(lines) else ""
                    if not following.startswith("D.C."):
                        raise MemoParseError(
                            f"'48 States and' is not followed by 'D.C.': {following!r}"
                        )
                    text = line + " " + following
                amounts = _amounts(text)
                if amounts:
                    rows[area] = amounts
    return rows


def deductions(pages: list[Page]) -> dict[str, Any]:
    page, start = _find(pages, "Standard Deductions")
    standard = _area_rows(page, start, "Maximum Excess Shelter Deductions")
    _, cap_start = _find(pages, "Maximum Excess Shelter Deductions")
    caps = _area_rows(page, cap_start, "Maximum Homeless Shelter Deductions")
    _, homeless_start = _find(pages, "Maximum Homeless Shelter Deductions")
    homeless = _area_rows(page, homeless_start, None)
    for name, table, width in (
        ("standard", standard, 5),
        ("cap", caps, 1),
        ("homeless", homeless, 1),
    ):
        if sorted(table) != sorted(a for _, a in _DEDUCTION_AREAS):
            raise MemoParseError(f"{name} deduction table areas: {sorted(table)}")
        if any(len(v) != width for v in table.values()):
            raise MemoParseError(f"{name} deduction table has a row with the wrong width")

    def by_size(values: list[int]) -> list[int]:
        # Printed columns: sizes 1-2, 3, 4, 5, 6+. Sizes 1 through 6 are listed explicitly;
        # size 6 applies to every larger household.
        one_two, three, four, five, six_plus = values
        return [one_two, one_two, three, four, five, six_plus]

    return {
        "standard_deduction": {
            "source": _source(page, "Standard Deductions"),
            "applies_from_size_6": "the size-6 amount applies to every larger household",
            "areas": {area: {"by_size": by_size(v)} for area, v in standard.items()},
        },
        "excess_shelter_cap": {
            "source": _source(page, "Maximum Excess Shelter Deductions"),
            "areas": {area: v[0] for area, v in caps.items()},
        },
        "homeless_shelter_deduction": {
            "source": _source(page, "Maximum Homeless Shelter Deductions"),
            "areas": {area: v[0] for area, v in homeless.items()},
        },
    }


def asset_limits(pages: list[Page]) -> dict[str, Any]:
    page, start = _find(pages, "MAXIMUM ASSET LIMITS")
    elderly = general = None
    for line in page.lines[start:]:
        if "age 60 or older or is disabled" in line:
            elderly = _amounts(line)
        elif line.startswith("All other households"):
            general = _amounts(line)
    if not elderly or not general:
        raise MemoParseError("asset limit rows not found")
    return {
        "source": _source(page, "Maximum Asset Limits"),
        "general": general[0],
        "elderly_or_disabled_member": elderly[0],
    }


def build(pdf: Path = MEMO, meta_path: Path = SOURCE_META) -> dict[str, Any]:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))[SOURCE_ID]
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if digest != meta["sha256"]:
        raise MemoParseError(f"{pdf} SHA-256 {digest} does not match {meta_path}")
    pages = read_pages(pdf, meta)

    allotments: dict[str, Any] = {}
    for heading, columns_spec in ALLOTMENT_TABLES:
        allotments.update(allotment_table(pages, heading, columns_spec))

    return {
        "schema_version": 1,
        "fiscal_year": 2027,
        "effective_from": "2026-10-01",
        "effective_to": "2027-09-30",
        "money_unit": "cents",
        "sources": {SOURCE_ID: {**meta, "file": pdf.as_posix()}},
        "income_limits": {
            "net_100_percent": income_table(
                pages,
                "(100 Percent of Poverty Level)",
                "Net Monthly Income Eligibility Standards (100 Percent of Poverty Level)",
            ),
            "gross_130_percent": income_table(
                pages,
                "(130 Percent of Poverty Level)",
                "Gross Monthly Income Eligibility Standards (130 Percent of Poverty Level)",
            ),
            "gross_165_percent_separate_elderly_disabled": income_table(
                pages,
                "(165 Percent of Poverty Level)",
                "Gross Monthly Income Eligibility Standards for Households Where Elderly "
                "Disabled Are a Separate Household (165 Percent of Poverty Level)",
            ),
        },
        "max_allotment": allotments,
        "minimum_benefit": minimum_benefit(pages),
        **deductions(pages),
        "asset_limits": asset_limits(pages),
    }


def memo_text(pdf: Path = MEMO) -> str:
    """The memo's extracted text, page by page, committed beside the PDF for readers and review."""
    reader = PdfReader(pdf)
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    parts = [f"Text extracted from {pdf.name} (SHA-256 {digest}) by tools/params/cola_memo.py."]
    for number, page in enumerate(reader.pages, start=1):
        lines = [line.strip() for line in page.extract_text().splitlines()]
        parts.append(f"=== page {number} ===")
        parts.extend(line for line in lines if line)
    return "\n".join(parts) + "\n"


def render(params: dict[str, Any]) -> str:
    return json.dumps(params, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build FY2027 parameters from the COLA memo.")
    parser.add_argument("command", choices=("build", "check"))
    args = parser.parse_args(argv)
    outputs = {OUTPUT: render(build()), MEMO_TEXT: memo_text()}
    if args.command == "check":
        stale = [p for p, c in outputs.items() if not p.exists() or p.read_text("utf-8") != c]
        for path in stale:
            print(f"{path} differs from the memo; run python -m tools.params.cola_memo build")
        if not stale:
            print("parameters and memo text match the memo")
        return 1 if stale else 0
    for path, content in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
