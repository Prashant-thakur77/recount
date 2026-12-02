"""Generate the snap-rules skill's fiscal-year tables from the parameter files.

    python -m tools.skills.fy_tables          # rewrite the reference file
    python -m tools.skills.fy_tables --check  # exit 1 when the file is out of date

No number in the output is typed by hand: every amount is read from engine/params/fy*.json
(and the fixed regulatory numbers from engine/params/regulatory.json), with the source each
table cites.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PARAMS = ROOT / "engine" / "params"
_PARAM_FILE = re.compile(r"^fy(\d{4})\.json$")
OUT = ROOT / ".claude" / "skills" / "snap-rules" / "references" / "fy-tables.md"
INCOME_TABLES = (
    ("gross_130_percent", "Gross income limit (130% of poverty)"),
    ("net_100_percent", "Net income limit (100% of poverty)"),
    ("gross_165_percent_separate_elderly_disabled", "165% limit (separate elderly/disabled unit)"),
)
AREA_ORDER = (
    "contiguous",
    "alaska",
    "alaska_urban",
    "alaska_rural_1",
    "alaska_rural_2",
    "hawaii",
    "guam",
    "virgin_islands",
)


def dollars(cents: int) -> str:
    """Integer cents as dollars, with cents shown only when there are any. No float."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{part:02d}" if part else f"{sign}${whole:,}"


def _areas(keys: Any) -> list[str]:
    names = list(keys)
    return sorted(names, key=lambda a: AREA_ORDER.index(a) if a in AREA_ORDER else len(AREA_ORDER))


def _cite(source: dict[str, Any]) -> str:
    page = f", p. {source['page']}" if source.get("page") else ""
    return (
        f"Source: {source['table']}{page} ({source['source_id']}; {source['url']}, "
        f"retrieved {source['retrieved']})."
    )


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _by_size_table(tables: dict[str, dict[str, Any]], extra_rows: bool) -> list[str]:
    areas = _areas(tables)
    longest = max(len(tables[a]["by_size"]) for a in areas)
    lines = [_row(["Unit size", *areas]), _row(["---"] * (len(areas) + 1))]
    for size in range(1, longest + 1):
        cells = [
            dollars(tables[a]["by_size"][size - 1]) if size <= len(tables[a]["by_size"]) else ""
            for a in areas
        ]
        lines.append(_row([str(size), *cells]))
    if extra_rows:
        lines.append(
            _row(["Each additional", *[dollars(tables[a]["each_additional"]) for a in areas]])
        )
    return lines


def _income(data: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for key, title in INCOME_TABLES:
        table = data["income_limits"].get(key)
        lines += [f"### {title}", ""]
        if table is None:
            lines += [f"Not in the source for this year (`income_limits.{key}` is null).", ""]
            continue
        lines += _by_size_table(table["areas"], extra_rows=True)
        lines += ["", f"Parameter: `income_limits.{key}`. {_cite(table['source'])}", ""]
    return lines


def _max_allotment(data: dict[str, Any]) -> list[str]:
    tables: dict[str, dict[str, Any]] = data["max_allotment"]
    areas = _areas(tables)
    lines = ["### Maximum allotment", ""]
    lines += _by_size_table(tables, extra_rows=True)
    lines.append(
        _row(
            [
                "Additions stop after size",
                *[str(tables[a]["each_additional_through_size"] or "no limit") for a in areas],
            ]
        )
    )
    lines.append(
        _row(
            [
                "Size 18 and over",
                *[
                    dollars(tables[a]["size_18_and_over"])
                    if tables[a]["size_18_and_over"] is not None
                    else "not printed"
                    for a in areas
                ],
            ]
        )
    )
    lines += ["", "Parameter: `max_allotment.<area>`. Each area cites its own table:", ""]
    lines += [f"- `{a}`: {_cite(tables[a]['source'])}" for a in areas]
    return [*lines, ""]


def _standard_deduction(data: dict[str, Any]) -> list[str]:
    table = data["standard_deduction"]
    lines = ["### Standard deduction", ""]
    lines += _by_size_table(table["areas"], extra_rows=False)
    lines += [
        "",
        "The last size listed applies to every larger unit"
        + (f" ({table['applies_from_size_6']})." if table.get("applies_from_size_6") else "."),
        f"Parameter: `standard_deduction`. {_cite(table['source'])}",
        "",
    ]
    return lines


def _by_area(data: dict[str, Any], key: str, title: str) -> list[str]:
    table = data[key]
    areas = _areas(table["areas"])
    lines = [f"### {title}", "", _row(["Area", "Amount"]), _row(["---", "---"])]
    lines += [_row([a, dollars(table["areas"][a])]) for a in areas]
    if key == "minimum_benefit":
        lines += ["", f"Applies to units of 1 to {table['max_unit_size']} people."]
    return [*lines, "", f"Parameter: `{key}`. {_cite(table['source'])}", ""]


def _assets(data: dict[str, Any]) -> list[str]:
    table = data["asset_limits"]
    return [
        "### Asset limits",
        "",
        _row(["Unit", "Limit"]),
        _row(["---", "---"]),
        _row(["General", dollars(table["general"])]),
        _row(["With an elderly or disabled member", dollars(table["elderly_or_disabled_member"])]),
        "",
        f"Parameter: `asset_limits`. {_cite(table['source'])}",
        "",
    ]


def _year(data: dict[str, Any]) -> list[str]:
    year = data["fiscal_year"]
    lines = [
        f"## FY{year} (effective {data['effective_from']} to {data['effective_to']})",
        "",
        f"From `engine/params/fy{year}.json`. Documents:",
        "",
    ]
    for source_id, source in data["sources"].items():
        lines.append(
            f"- `{source_id}`: {source['document']} ({source['url']}, retrieved "
            f"{source['retrieved']}, SHA-256 `{source['sha256']}`)"
        )
    lines.append("")
    lines += _income(data)
    lines += _max_allotment(data)
    lines += _standard_deduction(data)
    lines += _by_area(data, "minimum_benefit", "Minimum benefit")
    lines += _by_area(data, "excess_shelter_cap", "Excess shelter deduction cap")
    lines += _by_area(data, "homeless_shelter_deduction", "Homeless shelter deduction")
    lines += _assets(data)
    return lines


def _regulatory(data: dict[str, Any]) -> list[str]:
    lines = [
        "## Fixed by regulation (every fiscal year)",
        "",
        "From `engine/params/regulatory.json`. Each value is quoted from its registry excerpt.",
        "",
        _row(["Parameter", "Value", "Excerpt", "Quote"]),
        _row(["---"] * 4),
    ]
    for name, entry in data["values"].items():
        value = dollars(entry["value"]) if name.endswith("_cents") else f"{entry['value']}%"
        lines.append(_row([f"`regulatory.{name}`", value, entry["excerpt_id"], entry["quote"]]))
    return [*lines, ""]


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def fiscal_years(params_dir: Path = PARAMS) -> list[int]:
    """Every year with a parameter file, newest first, so a new year is never left out."""
    found = (_PARAM_FILE.match(path.name) for path in params_dir.iterdir())
    return sorted((int(match.group(1)) for match in found if match), reverse=True)


def render(params_dir: Path = PARAMS) -> str:
    lines = [
        "# Fiscal-year tables",
        "",
        "<!-- GENERATED by `python -m tools.skills.fy_tables` from engine/params/*.json. "
        "Do not edit by hand. -->",
        "",
        "All amounts are monthly. The engine stores them as integer cents; they are shown here in "
        "dollars. The JSON files are the authority: if this page and a file disagree, regenerate "
        "this page.",
        "",
    ]
    for year in fiscal_years(params_dir):
        data = _load(params_dir / f"fy{year}.json")
        # the engine refuses a file whose fiscal_year differs from its name; so does this page
        if data.get("fiscal_year") != year:
            raise ValueError(f"fy{year}.json says fiscal_year {data.get('fiscal_year')!r}")
        lines += _year(data)
    lines += _regulatory(_load(params_dir / "regulatory.json"))
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the snap-rules FY tables.")
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    try:
        text = render()
    except ValueError as error:
        print(f"cannot generate the tables: {error}")
        return 1
    if args.check:
        current = args.out.read_text(encoding="utf-8") if args.out.is_file() else ""
        if current != text:
            print(f"{args.out} is out of date: run python -m tools.skills.fy_tables")
            return 1
        print(f"{args.out} is up to date")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
