"""engine/params/fy2027.json is valid, sourced, and matches the USDA FY2027 COLA memo."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pypdf import PdfReader

from tools.params import cola_memo
from tools.params.money import dollars_to_cents
from tools.params.validate import validate_params

ROOT = Path(__file__).resolve().parents[2]
PARAMS = ROOT / "engine" / "params" / "fy2027.json"
SCHEMA = ROOT / "engine" / "params" / "schema.json"
MEMO = ROOT / "data" / "sources" / "usda" / "fna.snap-cola2027.pdf"


@pytest.fixture(scope="module")
def params() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(PARAMS.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def _printed(cents: int) -> str:
    """133000 -> '$1,330'; 20566 -> '$205.66'. The inverse of the memo's own formatting."""
    dollars, remainder = divmod(cents, 100)
    text = f"${dollars:,}"
    return text if remainder == 0 else f"{text}.{remainder:02d}"


# --- the file is valid and complete -------------------------------------------------------


def test_schema_accepts_the_file(params: dict[str, Any], validator: Draft202012Validator) -> None:
    assert list(validator.iter_errors(params)) == []


def test_memo_checksum_matches_the_recorded_source(params: dict[str, Any]) -> None:
    source = params["sources"]["USDA-COLA-FY2027"]
    assert hashlib.sha256(MEMO.read_bytes()).hexdigest() == source["sha256"]
    assert source["url"].endswith("fna.snap-cola2027.pdf")


def test_file_regenerates_from_the_memo() -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(ROOT)
        assert PARAMS.read_text(encoding="utf-8") == cola_memo.render(cola_memo.build())


def test_every_amount_is_integer_cents(params: dict[str, Any]) -> None:
    def walk(node: Any, path: str) -> Iterator[tuple[str, Any]]:
        if isinstance(node, dict):
            for key, value in node.items():
                yield from walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for i, value in enumerate(node):
                yield from walk(value, f"{path}[{i}]")
        else:
            yield path, node

    floats = [path for path, value in walk(params, "$") if isinstance(value, float)]
    assert floats == []


# --- every row is printed, exactly, on the page its source cites ------------------------
#
# Independent of the parser: each expected line is rebuilt from the JSON in the column order the
# memo prints (declared here, next to the memo's own header text) and must equal a whole line of
# the cited page, inside that table's block. Exact lines catch a swapped area column and stop
# "$25" from matching inside "$250".


@pytest.fixture(scope="module")
def page_lines() -> dict[int, list[str]]:
    reader = PdfReader(MEMO)
    pages = {}
    for number, page in enumerate(reader.pages, start=1):
        lines = [line.strip() for line in page.extract_text().splitlines()]
        pages[number] = [line for line in lines if line]
    return pages


def _block(lines: list[str], heading: str, length: int) -> list[str]:
    assert heading in lines, f"heading {heading!r} not on page"
    start = lines.index(heading)
    return lines[start : start + length]


def _row(label: str, cents: list[int]) -> str:
    return " ".join([label, *(_printed(c) for c in cents)])


INCOME_HEADER = "Household Size 48 States, D.C., Guam, Virgin Islands Alaska Hawaii"
INCOME_AREAS = ("contiguous", "alaska", "hawaii")  # the three printed columns, in order
INCOME_BLOCKS = {
    "net_100_percent": "(100 Percent of Poverty Level)",
    "gross_130_percent": "(130 Percent of Poverty Level)",
    "gross_165_percent_separate_elderly_disabled": "(165 Percent of Poverty Level)",
}


@pytest.mark.parametrize("table", list(INCOME_BLOCKS))
def test_income_rows_are_printed_on_the_cited_page(
    params: dict[str, Any], page_lines: dict[int, list[str]], table: str
) -> None:
    data = params["income_limits"][table]
    assert data["source"]["table"].endswith(INCOME_BLOCKS[table])
    block = _block(page_lines[data["source"]["page"]], INCOME_BLOCKS[table], 13)
    assert INCOME_HEADER in block
    areas = [data["areas"][a] for a in INCOME_AREAS]
    for size in range(8):
        assert _row(str(size + 1), [a["by_size"][size] for a in areas]) in block
    assert _row("member", [a["each_additional"] for a in areas]) in block


ALLOTMENT_BLOCKS = {
    "Maximum SNAP Allotments for 48 States and D.C.": ("contiguous",),
    "Maximum SNAP Allotments for Guam": ("guam",),
    "Maximum SNAP Allotments for U.S. Virgin Islands": ("virgin_islands",),
    "Maximum SNAP Allotments for Alaska": ("alaska_urban", "alaska_rural_1", "alaska_rural_2"),
    "Maximum SNAP Allotments for Hawaii": ("hawaii",),
}
ALLOTMENT_HEADERS = {
    "Maximum SNAP Allotments for 48 States and D.C.": "Household Size 48 States and D.C.",
    "Maximum SNAP Allotments for Guam": "Household Size Guam",
    "Maximum SNAP Allotments for U.S. Virgin Islands": "Household Size Virgin Islands",
    "Maximum SNAP Allotments for Alaska": (
        "Household Size Alaska (Urban) Alaska (Rural 1) Alaska (Rural 2)"
    ),
    "Maximum SNAP Allotments for Hawaii": "Household Size Hawaii",
}


@pytest.mark.parametrize("heading", list(ALLOTMENT_BLOCKS))
def test_allotment_rows_are_printed_on_the_cited_page(
    params: dict[str, Any], page_lines: dict[int, list[str]], heading: str
) -> None:
    areas = [params["max_allotment"][a] for a in ALLOTMENT_BLOCKS[heading]]
    assert all(a["source"]["table"] == heading for a in areas)
    pages = {a["source"]["page"] for a in areas}
    assert len(pages) == 1, f"areas of one printed table cite different pages: {pages}"
    block = _block(page_lines[pages.pop()], heading, 12)
    assert block[1] == ALLOTMENT_HEADERS[heading]
    for size in range(8):
        assert _row(str(size + 1), [a["by_size"][size] for a in areas]) in block
    per_person = " ".join(f"{_printed(a['each_additional'])} per additional person" for a in areas)
    through = {a["each_additional_through_size"] for a in areas}
    assert len(through) == 1
    assert f"9-{through.pop()} {per_person}" in block
    assert _row("18+", [a["size_18_and_over"] for a in areas]) in block


def test_minimum_benefit_row_is_printed_in_column_order(
    params: dict[str, Any], page_lines: dict[int, list[str]]
) -> None:
    minimum = params["minimum_benefit"]
    assert minimum["source"]["table"].upper() == "MINIMUM SNAP ALLOTMENTS"
    block = _block(page_lines[minimum["source"]["page"]], "MINIMUM SNAP ALLOTMENTS", 9)
    header = " ".join(block)
    order = ("contiguous", "guam", "virgin_islands", "alaska_urban", "alaska_rural_1",
             "alaska_rural_2", "hawaii")  # fmt: skip
    labels = ("48 States", "and D.C. Guam U.S. Virgin Islands Alaska (Urban) Alaska (Rural 1) "
              "Alaska (Rural 2) Hawaii")  # fmt: skip
    assert all(label in header for label in labels)
    label = f"1 \u2013 {minimum['max_unit_size']}"
    assert _row(label, [minimum["areas"][a] for a in order]) in block


DEDUCTION_LABELS = {
    "contiguous": "D.C.",
    "alaska": "Alaska",
    "hawaii": "Hawaii",
    "guam": "Guam",
    "virgin_islands": "Virgin Islands",
}


def test_standard_deduction_rows_are_printed(
    params: dict[str, Any], page_lines: dict[int, list[str]]
) -> None:
    std = params["standard_deduction"]
    assert std["source"]["table"] == "Standard Deductions"
    block = _block(page_lines[std["source"]["page"]], "Standard Deductions", 20)
    assert "Area 1-2 3 4 5 6+" in block
    for area, label in DEDUCTION_LABELS.items():
        sizes = std["areas"][area]["by_size"]
        assert sizes[0] == sizes[1], f"{area}: sizes 1 and 2 share the 1-2 column"
        assert _row(label, sizes[1:]) in block, area


@pytest.mark.parametrize(
    ("name", "heading"),
    [
        ("excess_shelter_cap", "Maximum Excess Shelter Deductions"),
        ("homeless_shelter_deduction", "Maximum Homeless Shelter Deductions"),
    ],
)
def test_area_amount_rows_are_printed(
    params: dict[str, Any], page_lines: dict[int, list[str]], name: str, heading: str
) -> None:
    table = params[name]
    assert table["source"]["table"] == heading
    block = _block(page_lines[table["source"]["page"]], heading, 7)
    labels = {**DEDUCTION_LABELS, "contiguous": "48 States and D.C."}
    for area, label in labels.items():
        assert _row(label, [table["areas"][area]]) in block, area


def test_asset_rows_are_printed(params: dict[str, Any], page_lines: dict[int, list[str]]) -> None:
    assets = params["asset_limits"]
    assert assets["source"]["table"].upper() == "MAXIMUM ASSET LIMITS"
    block = _block(page_lines[assets["source"]["page"]], "MAXIMUM ASSET LIMITS", 8)
    assert _row("All other households", [assets["general"]]) in block
    assert _row("age 60 or older or is disabled*", [assets["elderly_or_disabled_member"]]) in block


def test_every_table_source_names_document_url_and_date(params: dict[str, Any]) -> None:
    document = params["sources"]["USDA-COLA-FY2027"]
    sources = [t["source"] for t in params["income_limits"].values()]
    sources += [t["source"] for t in params["max_allotment"].values()]
    sources += [params[k]["source"] for k in ("minimum_benefit", "standard_deduction",
                "excess_shelter_cap", "homeless_shelter_deduction", "asset_limits")]  # fmt: skip
    for source in sources:
        assert source["document"] == document["document"]
        assert source["url"] == document["url"]
        assert source["retrieved"] == document["retrieved"]
        assert source["table"] and source["page"] >= 1


def test_spec_headline_values(params: dict[str, Any]) -> None:
    """The SPEC section 4.2 values for the 48 States and D.C."""
    gross = params["income_limits"]["gross_130_percent"]["areas"]["contiguous"]
    net = params["income_limits"]["net_100_percent"]["areas"]["contiguous"]
    allot = params["max_allotment"]["contiguous"]
    assert gross["by_size"][0] == dollars_to_cents("$1,729") and gross["each_additional"] == 61600
    assert net["by_size"][2] == dollars_to_cents("$2,277") and net["each_additional"] == 47400
    assert allot["by_size"][2] == 80800 and allot["each_additional"] == 22500
    assert allot["size_18_and_over"] == 388700
    assert params["minimum_benefit"]["areas"]["contiguous"] == 2500
    assert params["excess_shelter_cap"]["areas"]["contiguous"] == 76900
    assert params["homeless_shelter_deduction"]["areas"]["contiguous"] == 20566
    assert params["standard_deduction"]["areas"]["contiguous"]["by_size"] == [
        21700, 21700, 21700, 22900, 26800, 30800,
    ]  # fmt: skip
    assert params["asset_limits"]["elderly_or_disabled_member"] == 475000


def test_tables_increase_with_household_size(params: dict[str, Any]) -> None:
    for name, table in params["income_limits"].items():
        for area, row in table["areas"].items():
            assert row["by_size"] == sorted(set(row["by_size"])), f"{name}.{area}"
    for area, table in params["max_allotment"].items():
        assert table["by_size"] == sorted(set(table["by_size"])), area
        size_17 = table["by_size"][-1] + 9 * table["each_additional"]
        assert table["size_18_and_over"] >= size_17, area


def test_minimum_benefit_is_a_table_value_not_a_formula(params: dict[str, Any]) -> None:
    """8% of the one-person maximum, rounded to the nearest dollar, matches every area but one.

    The memo sets $25 for the 48 States and D.C., where 8% of $306 is $24.48. The engine must
    read the minimum from this table; computing it would under-pay one- and two-person units.
    """

    def eight_percent(cents: int) -> int:
        return ((cents * 8 + 5000) // 10000) * 100  # nearest whole dollar, half up

    differing = {
        area: (params["minimum_benefit"]["areas"][area], eight_percent(table["by_size"][0]))
        for area, table in params["max_allotment"].items()
        if params["minimum_benefit"]["areas"][area] != eight_percent(table["by_size"][0])
    }
    assert differing == {"contiguous": (2500, 2400)}


# --- the schema rejects bad files -----------------------------------------------------------


def _errors(validator: Draft202012Validator, data: dict[str, Any]) -> list[str]:
    return [error.message for error in validator.iter_errors(data)]


def test_schema_rejects_a_missing_source(
    params: dict[str, Any], validator: Draft202012Validator
) -> None:
    bad = copy.deepcopy(params)
    del bad["excess_shelter_cap"]["source"]
    assert any("'source' is a required property" in m for m in _errors(validator, bad))


def test_schema_rejects_a_float_amount(
    params: dict[str, Any], validator: Draft202012Validator
) -> None:
    bad = copy.deepcopy(params)
    bad["homeless_shelter_deduction"]["areas"]["contiguous"] = 205.66
    assert any("is not of type 'integer'" in m for m in _errors(validator, bad))


def test_schema_rejects_a_missing_household_size(
    params: dict[str, Any], validator: Draft202012Validator
) -> None:
    bad = copy.deepcopy(params)
    bad["max_allotment"]["contiguous"]["by_size"] = bad["max_allotment"]["contiguous"]["by_size"][
        :7
    ]
    assert any("is too short" in m for m in _errors(validator, bad))


def test_schema_rejects_a_table_without_page(
    params: dict[str, Any], validator: Draft202012Validator
) -> None:
    bad = copy.deepcopy(params)
    del bad["income_limits"]["net_100_percent"]["source"]["page"]
    assert any("'page' is a required property" in m for m in _errors(validator, bad))


# --- the money parser never uses floats ------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "cents"),
    [("$1,330", 133000), ("$205.66", 20566), ("$25", 2500), ("3,887", 388700), ("$0.05", 5)],
)
def test_dollars_to_cents(text: str, cents: int) -> None:
    assert dollars_to_cents(text) == cents


@pytest.mark.parametrize("text", ["$1,33", "$12.5", "1.2.3", "", "$-5", "$1,330.666"])
def test_dollars_to_cents_rejects_malformed(text: str) -> None:
    with pytest.raises(ValueError):
        dollars_to_cents(text)


def test_row_check_catches_swapped_area_columns(
    params: dict[str, Any], page_lines: dict[int, list[str]]
) -> None:
    swapped = copy.deepcopy(params)
    areas = swapped["income_limits"]["net_100_percent"]["areas"]
    areas["alaska"], areas["hawaii"] = areas["hawaii"], areas["alaska"]
    with pytest.raises(AssertionError):
        test_income_rows_are_printed_on_the_cited_page(swapped, page_lines, "net_100_percent")


def test_row_check_catches_a_prefix_match(
    params: dict[str, Any], page_lines: dict[int, list[str]]
) -> None:
    wrong = copy.deepcopy(params)
    wrong["max_allotment"]["contiguous"]["by_size"][0] = 3000  # "$30" is a prefix of "$306"
    with pytest.raises(AssertionError):
        test_allotment_rows_are_printed_on_the_cited_page(
            wrong, page_lines, "Maximum SNAP Allotments for 48 States and D.C."
        )


@pytest.mark.parametrize(
    "path",
    [
        ("income_limits", "gross_130_percent", "areas", "alaska"),
        ("max_allotment", "hawaii"),
        ("minimum_benefit", "areas", "guam"),
        ("standard_deduction", "areas", "virgin_islands"),
        ("excess_shelter_cap", "areas", "alaska"),
        ("homeless_shelter_deduction", "areas", "hawaii"),
    ],
)
def test_schema_rejects_a_missing_area(
    params: dict[str, Any], validator: Draft202012Validator, path: tuple[str, ...]
) -> None:
    bad = copy.deepcopy(params)
    node = bad
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    assert any(f"'{path[-1]}' is a required property" in m for m in _errors(validator, bad))


def test_committed_memo_text_matches_the_pdf() -> None:
    text_file = ROOT / "data" / "sources" / "usda" / "fna.snap-cola2027.txt"
    assert text_file.read_text(encoding="utf-8") == cola_memo.memo_text(MEMO)


def test_row_check_catches_a_wrong_table_citation(
    params: dict[str, Any], page_lines: dict[int, list[str]]
) -> None:
    wrong = copy.deepcopy(params)
    wrong["max_allotment"]["alaska_rural_2"]["source"]["page"] = 4
    with pytest.raises(AssertionError):
        test_allotment_rows_are_printed_on_the_cited_page(
            wrong, page_lines, "Maximum SNAP Allotments for Alaska"
        )
    wrong = copy.deepcopy(params)
    wrong["excess_shelter_cap"]["source"]["table"] = "Standard Deductions"
    with pytest.raises(AssertionError):
        test_area_amount_rows_are_printed(
            wrong, page_lines, "excess_shelter_cap", "Maximum Excess Shelter Deductions"
        )


def test_every_table_cites_a_recorded_source(params: dict[str, Any]) -> None:
    def source_ids(node: Any) -> Iterator[str]:
        if isinstance(node, dict):
            if isinstance(node.get("source"), dict):
                yield node["source"]["source_id"]
            for value in node.values():
                yield from source_ids(value)

    cited = set(source_ids({k: v for k, v in params.items() if k != "sources"}))
    assert cited and cited <= set(params["sources"])


def _page(lines: list[str]) -> cola_memo.Page:
    return cola_memo.Page(
        1, lines, {"document": "d", "url": "https://x", "retrieved": "2026-12-01"}
    )


def test_parser_refuses_a_table_with_a_missing_row() -> None:
    first = ["Heading", "1 $10", "2 $20", "4 $40", "5 $50", "6 $60", "7 $70", "8 $80"]
    second = ["Next table", *(f"{n} ${n}{n}" for n in range(1, 9))]
    lines = first + second
    with pytest.raises(cola_memo.MemoParseError, match="size-3 row"):
        cola_memo._size_rows(_page(lines), 0, 1)


@pytest.mark.parametrize("row", ["Alaska $205.6", "Alaska $205.666", "Alaska $20,5"])
def test_parser_refuses_a_malformed_amount(row: str) -> None:
    with pytest.raises(ValueError):
        amounts = cola_memo._amounts(row)
        if len(amounts) != 1:
            raise ValueError(f"row did not yield exactly one amount: {amounts}")


def test_parser_refuses_a_table_whose_first_row_is_missing() -> None:
    guam = ["Maximum SNAP Allotments for Guam", "Household Size Guam",
            *(f"{n} ${n}0" for n in range(2, 9))]  # fmt: skip
    vi = ["Maximum SNAP Allotments for U.S. Virgin Islands", "Household Size Virgin Islands",
          *(f"{n} ${n}1" for n in range(1, 9))]  # fmt: skip
    with pytest.raises(cola_memo.MemoParseError, match="no size-1 row"):
        cola_memo._size_rows(_page(guam + vi), 0, 1)


def test_parser_refuses_a_split_label_without_its_continuation() -> None:
    lines = ["Standard Deductions", "48 States and", "Alaska $371 $371 $371 $371 $385"]
    with pytest.raises(cola_memo.MemoParseError, match=r"not followed by 'D\.C\.'"):
        cola_memo._area_rows(_page(lines), 0, None)


def test_guam_and_virgin_islands_read_the_shared_printed_column(params: dict[str, Any]) -> None:
    for name, table in params["income_limits"].items():
        areas = table["areas"]
        for area in ("contiguous", "guam", "virgin_islands"):
            assert areas[area]["printed_column"] == "48 States, D.C., Guam, Virgin Islands", name
            assert areas[area]["by_size"] == areas["contiguous"]["by_size"], (name, area)
            assert areas[area]["each_additional"] == areas["contiguous"]["each_additional"]


def test_schema_rejects_an_impossible_date(
    params: dict[str, Any], validator: Draft202012Validator
) -> None:
    bad = copy.deepcopy(params)
    bad["sources"]["USDA-COLA-FY2027"]["retrieved"] = "2026-02-31"
    assert any("is not a 'date'" in m for m in _errors(validator, bad))


def test_parser_refuses_reordered_alaska_columns() -> None:
    lines = ["Maximum SNAP Allotments for Alaska",
             "Household Size Alaska (Rural 1) Alaska (Urban) Alaska (Rural 2)",
             *(f"{n} ${n}0 ${n}1 ${n}2" for n in range(1, 9)),
             "9-17 $1 per additional person $2 per additional person $3 per additional person",
             "18+ $4 $5 $6"]  # fmt: skip
    with pytest.raises(cola_memo.MemoParseError, match="column header"):
        cola_memo.allotment_table(
            [_page(lines)], "Maximum SNAP Allotments for Alaska", cola_memo.ALLOTMENT_TABLES[3][1]
        )


def test_full_validation_accepts_the_file(params: dict[str, Any]) -> None:
    assert validate_params(params) == []


def test_full_validation_rejects_a_whole_number_float(params: dict[str, Any]) -> None:
    bad = copy.deepcopy(params)
    bad["max_allotment"]["contiguous"]["by_size"][0] = 30600.0
    assert list(Draft202012Validator(json.loads(SCHEMA.read_text())).iter_errors(bad)) == [], (
        "JSON Schema alone accepts 30600.0, which is why validate_params exists"
    )
    assert any("is a float" in e for e in validate_params(bad))


@pytest.mark.parametrize(
    ("field", "value"),
    [("fiscal_year", 2026), ("effective_from", "2027-10-01"), ("effective_to", "2026-09-30")],
)
def test_full_validation_rejects_a_mismatched_fiscal_year(
    params: dict[str, Any], field: str, value: Any
) -> None:
    bad = copy.deepcopy(params)
    bad[field] = value
    assert any("does not match fiscal year" in e for e in validate_params(bad))


@pytest.mark.parametrize(
    "data", [[], "text", 7, None, {"fiscal_year": True}, {"fiscal_year": 10000}, {}]
)
def test_full_validation_reports_malformed_input_without_raising(data: Any) -> None:
    assert validate_params(data)


def test_validator_cli_reports_unreadable_json(tmp_path: Path) -> None:
    from tools.params.validate import main

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert main([str(broken)]) == 1
