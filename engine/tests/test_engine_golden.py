"""Golden households must match exactly (SPEC 5.1: 100% exact)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from recount_engine import Household, Options, Status, calculate

GOLDEN = Path(__file__).resolve().parents[2] / "data" / "golden" / "households.yaml"
CASES: list[dict[str, Any]] = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["cases"]


def test_there_are_enough_golden_cases() -> None:
    assert len(CASES) >= 11
    assert any(case["source"]["kind"] == "published_example" for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_every_case_cites_a_source_and_shows_its_working(case: dict[str, Any]) -> None:
    source = case["source"]
    assert source["url"].startswith("https://") and source["retrieved"] and source["document"]
    assert case["working"].strip()


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_golden_household(case: dict[str, Any]) -> None:
    result = calculate(Household(**case["household"]), Options(**case.get("options", {})))
    expected = case["expected"]
    assert result.status == Status(expected["status"]), result.inconclusive_reasons
    assert result.allotment_cents == expected["allotment_cents"]
    # 7 CFR 273.9(d)(6)(i): the higher allotment verified actual costs would give, else None.
    assert result.if_costs_verified_allotment_cents == expected.get(
        "if_costs_verified_allotment_cents"
    )
    if "net_income_cents" in expected:
        net = next(line for line in result.lines if line.id == "SNAP.NET_INCOME")
        assert net.amount_cents == expected["net_income_cents"]
