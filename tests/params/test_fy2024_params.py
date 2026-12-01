"""engine/params/fy2024.json matches the FY2024 QC technical documentation, Appendix F."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader
from recount_engine.params import load

from tools.params import appendix_f
from tools.params.validate import validate_params

ROOT = Path(__file__).resolve().parents[2]
PARAMS: dict[str, Any] = json.loads((ROOT / "engine/params/fy2024.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def pages() -> dict[int, list[str]]:
    reader = PdfReader(ROOT / "data/sources/usda/FY-2024-Tech-Doc.pdf")
    wanted = {t["source"]["page"] for t in PARAMS["income_limits"].values() if t}
    wanted |= {t["source"]["page"] for t in PARAMS["max_allotment"].values()}
    wanted |= {PARAMS[k]["source"]["page"] for k in ("minimum_benefit", "standard_deduction",
               "excess_shelter_cap", "homeless_shelter_deduction", "asset_limits")}  # fmt: skip
    out = {}
    for n in wanted:
        lines = [x.strip() for x in reader.pages[n - 1].extract_text().splitlines()]
        out[n] = [x for x in lines if x]
    return out


def _d(cents: int) -> str:
    dollars, rest = divmod(cents, 100)
    return f"{dollars:,}" if rest == 0 else f"{dollars:,}.{rest:02d}"


def test_valid_and_regenerates_from_the_pdf() -> None:
    assert validate_params(PARAMS) == []
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(ROOT)
        assert json.dumps(appendix_f.build(), indent=2, ensure_ascii=False) + "\n" == (
            ROOT / "engine/params/fy2024.json"
        ).read_text("utf-8")
        assert appendix_f.appendix_text() == (
            ROOT / "data/sources/usda/FY-2024-Tech-Doc.appendix-f.txt"
        ).read_text("utf-8")


@pytest.mark.parametrize("table", ["gross_130_percent", "net_100_percent"])
def test_income_rows_are_printed(pages: dict[int, list[str]], table: str) -> None:
    t = PARAMS["income_limits"][table]
    lines = pages[t["source"]["page"]]
    areas = [t["areas"][a] for a in ("contiguous", "alaska", "hawaii")]
    for size in range(8):
        assert f"{size + 1} " + " ".join(_d(a["by_size"][size]) for a in areas) in lines
    assert (
        "Each additional person " + " ".join(f"+{_d(a['each_additional'])}" for a in areas) in lines
    )


def test_allotment_rows_are_printed(pages: dict[int, list[str]]) -> None:
    areas = [PARAMS["max_allotment"][a] for a in appendix_f.ALLOTMENT_AREAS]
    lines = [x.replace("$", "") for x in pages[areas[0]["source"]["page"]]]
    for size in range(8):
        assert f"{size + 1} " + " ".join(_d(a["by_size"][size]) for a in areas) in lines


def test_deduction_and_minimum_rows_are_printed(pages: dict[int, list[str]]) -> None:
    std = PARAMS["standard_deduction"]
    lines = pages[std["source"]["page"]]
    cols = [std["areas"][a]["by_size"] for a in appendix_f.DEDUCTION_AREAS]
    assert "1 to 2 people " + " ".join(_d(c[0]) for c in cols) in lines
    assert "6 or more people " + " ".join(_d(c[5]) for c in cols) in lines
    cap = PARAMS["excess_shelter_cap"]["areas"]
    assert "(dollars) " + " ".join(_d(cap[a]) for a in appendix_f.DEDUCTION_AREAS) in lines
    minimum = PARAMS["minimum_benefit"]
    lines = pages[minimum["source"]["page"]]
    row = "1 to 2 people " + " ".join(_d(minimum["areas"][a]) for a in appendix_f.ALLOTMENT_AREAS)
    assert row in lines


def test_values_the_spec_cross_checks() -> None:
    """SPEC 4.3: CBPP's FY2024 figures and the tech doc text."""
    assert PARAMS["standard_deduction"]["areas"]["contiguous"]["by_size"] == [
        19800, 19800, 19800, 20800, 24400, 27900,
    ]  # fmt: skip
    assert PARAMS["excess_shelter_cap"]["areas"]["contiguous"] == 67200
    assert PARAMS["max_allotment"]["contiguous"]["by_size"][2] == 76600
    assert PARAMS["minimum_benefit"]["areas"]["contiguous"] == 2300
    assert PARAMS["homeless_shelter_deduction"]["areas"]["contiguous"] == 17966
    assert PARAMS["asset_limits"]["general"] == 275000
    assert PARAMS["asset_limits"]["elderly_or_disabled_member"] == 425000


def test_engine_reads_fy2024_without_a_large_household_cap() -> None:
    params = load(2024)
    assert params.max_allotment("contiguous", 20).cents == 175100 + 12 * 21900
    assert load(2027).max_allotment("contiguous", 20).cents == 388700  # FY2027 keeps its cap


def test_every_deduction_and_asset_value_is_printed(pages: dict[int, list[str]]) -> None:
    """Sizes 3 to 5, the homeless shelter deduction and the asset limits, against their pages."""
    std = PARAMS["standard_deduction"]
    lines = pages[std["source"]["page"]]
    cols = [std["areas"][a]["by_size"] for a in appendix_f.DEDUCTION_AREAS]
    assert cols[0][1] == cols[0][0]  # sizes 1 and 2 share the printed "1 to 2 people" row
    for size, label in ((3, "3 people"), (4, "4 people"), (5, "5 people")):
        assert f"{label} " + " ".join(_d(c[size - 1]) for c in cols) in lines
    homeless = PARAMS["homeless_shelter_deduction"]
    lines = pages[homeless["source"]["page"]]
    printed = " ".join(_d(homeless["areas"][a]) for a in appendix_f.DEDUCTION_AREAS)
    assert f"Homeless household shelter deduction (dollars)a {printed}" in lines
    limits = PARAMS["asset_limits"]
    text = " ".join(pages[limits["source"]["page"]])
    assert f"total countable assets of ${_d(limits['general'])} or less." in text
    assert f"allowed up to ${_d(limits['elderly_or_disabled_member'])} in countable assets" in text


def _appendix_pages() -> list[list[str]]:
    """The stored Appendix F extract, one list of lines per page."""
    text = (ROOT / "data/sources/usda/FY-2024-Tech-Doc.appendix-f.txt").read_text("utf-8")
    pages: list[list[str]] = []
    for line in text.splitlines()[1:]:
        if line.startswith("=== pdf page "):
            pages.append([])
        else:
            pages[-1].append(line)
    return pages


META = {"document": "doc", "url": "https://example.org", "retrieved": "2026-12-01"}
GROSS = "Table F.1. SNAP gross income screen, FY 2024"


def test_the_stored_extract_parses_to_the_committed_gross_limits() -> None:
    table = appendix_f.income_table(_appendix_pages(), META, GROSS)
    expected = PARAMS["income_limits"]["gross_130_percent"]["areas"]
    assert {a: v["by_size"] for a, v in table["areas"].items()} == {
        a: v["by_size"] for a, v in expected.items()
    }


def test_a_table_missing_its_rows_never_takes_the_next_tables_rows() -> None:
    pages = _appendix_pages()
    page = next(p for p in pages if GROSS in p)
    start = page.index(GROSS)
    end = page.index("Table F.2. SNAP net income screen, FY 2024")
    page[:] = (
        page[:start]
        + [line for line in page[start:end] if not re.match(r"^[1-8] |^Each additional", line)]
        + page[end:]
    )
    with pytest.raises(appendix_f.TechDocParseError):
        appendix_f.income_table(pages, META, GROSS)


def test_rows_must_follow_each_other_without_a_gap() -> None:
    pages = _appendix_pages()
    page = next(p for p in pages if GROSS in p)
    page.insert(page.index("5 3,807 4,760 4,378"), "Unexpected line inside the table")
    with pytest.raises(appendix_f.TechDocParseError):
        appendix_f.income_table(pages, META, GROSS)


@pytest.mark.parametrize(
    ("through", "cap"),
    [(17, None), (None, 388700)],
    ids=["cutoff-without-cap", "cap-without-cutoff"],
)
def test_the_large_household_cap_fields_are_set_together(
    through: int | None, cap: int | None
) -> None:
    for data in (
        copy.deepcopy(PARAMS),
        json.loads((ROOT / "engine/params/fy2027.json").read_text("utf-8")),
    ):
        data["max_allotment"]["contiguous"]["each_additional_through_size"] = through
        data["max_allotment"]["contiguous"]["size_18_and_over"] = cap
        assert validate_params(data), data["fiscal_year"]


@pytest.mark.parametrize(
    "path",
    [
        ("max_allotment", "contiguous", "each_additional_through_size"),
        ("income_limits", "gross_165_percent_separate_elderly_disabled"),
    ],
)
def test_only_fy2024_may_leave_out_what_its_source_does_not_print(path: tuple[str, ...]) -> None:
    """FY2024's Appendix F prints no large-household cap and no 165% table; other years do."""
    data = json.loads((ROOT / "engine/params/fy2027.json").read_text("utf-8"))
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = None
    if path[-1] == "each_additional_through_size":
        node["size_18_and_over"] = None
    assert validate_params(data)
