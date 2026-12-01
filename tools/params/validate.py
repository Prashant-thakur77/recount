"""Validate a parameter file: the JSON schema plus the checks JSON Schema cannot express.

    python -m tools.params.validate engine/params/fy2027.json

JSON Schema treats 30600.0 as an integer, and it cannot compare two fields. This module adds:
  - no float anywhere in the parsed file (money is integer cents);
  - the effective period is 1 October of the year before `fiscal_year` to 30 September of it.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).resolve().parents[2] / "engine" / "params" / "schema.json"


def _walk(node: Any, path: str = "$") -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{path}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, f"{path}[{index}]")
    else:
        yield path, node


def validate_params(data: Any, schema_path: Path = SCHEMA) -> list[str]:
    """Every problem with the parameter file; an empty list means it is valid.

    Any JSON value is accepted and reported on; nothing here raises on malformed input.
    """
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    errors = [
        f"{'/'.join(str(p) for p in error.absolute_path) or '$'}: {error.message}"
        for error in validator.iter_errors(data)
    ]
    errors += [f"{path}: {value!r} is a float; money must be integer cents"
               for path, value in _walk(data) if isinstance(value, float)]  # fmt: skip

    if not isinstance(data, dict):
        return errors
    year = data.get("fiscal_year")
    # bool is a subclass of int in Python, and dates need a year inside the schema's range.
    if isinstance(year, int) and not isinstance(year, bool) and 2000 <= year <= 2100:
        expected = {
            "effective_from": dt.date(year - 1, 10, 1).isoformat(),
            "effective_to": dt.date(year, 9, 30).isoformat(),
        }
        for field, value in expected.items():
            if data.get(field) != value:
                errors.append(f"{field}: {data.get(field)!r} does not match fiscal year {year}")
    return errors


def main(argv: list[str] | None = None) -> int:
    paths = [Path(arg) for arg in (argv if argv is not None else sys.argv[1:])]
    failed = 0
    for path in paths:
        try:
            problems = validate_params(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problems = [f"cannot read: {exc}"]
        print(f"{path}: {'ok' if not problems else f'{len(problems)} problem(s)'}")
        for problem in problems:
            print(f"  {problem}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
