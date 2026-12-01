"""Parameter lookups read the FY tables; nothing is hard-coded."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from recount_engine.params import MissingParameters, load

ENGINE = Path(__file__).resolve().parents[1] / "recount_engine"


def test_lookups_beyond_the_printed_sizes() -> None:
    params = load(2027)
    assert params.max_allotment("contiguous", 9).cents == 184100 + 22500
    assert params.max_allotment("contiguous", 17).cents == 184100 + 9 * 22500
    assert params.max_allotment("contiguous", 18).cents == 388700
    assert params.max_allotment("contiguous", 40).cents == 388700
    assert params.income_limit("gross", "contiguous", 9).cents == 603700 + 61600
    assert params.standard_deduction("contiguous", 9).cents == 30800  # size 6+ amount
    assert params.income_limit("net", "alaska_rural_1", 1).cents == 166300  # Alaska table


def test_missing_fiscal_year_is_refused() -> None:
    with pytest.raises(MissingParameters):
        load(2031)


def test_engine_code_holds_no_year_or_dollar_literals() -> None:
    """Amounts and years come from engine/params; integers in code are only small structure
    constants (sizes, indexes, cents per dollar)."""
    allowed = {0, 1, 2, 50, 100}
    bounds = {2000, 2100, 60}  # input validation bounds in household.py
    found: list[tuple[str, int, object]] = []
    for path in ENGINE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Constant):
                continue
            value = node.value
            is_bound = path.name == "household.py" and value in bounds
            if isinstance(value, float) or (
                type(value) is int and value not in allowed and not is_bound
            ):
                found.append((path.name, node.lineno, value))
    assert found == []
