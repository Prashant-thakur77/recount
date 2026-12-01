"""Explanation lines cite only the registry, and the benefit lines add up to the allotment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from recount_engine import Household, Options, Status, calculate
from recount_engine.explain import Explanation, UnknownExcerpt, registry
from recount_engine.rules import RULES, Rule

ROOT = Path(__file__).resolve().parents[2]
GOLDEN: list[dict[str, Any]] = yaml.safe_load(
    (ROOT / "data" / "golden" / "households.yaml").read_text(encoding="utf-8")
)["cases"]


@pytest.mark.parametrize("rule_id", sorted(RULES))
def test_every_rule_cites_an_excerpt_in_the_registry(rule_id: str) -> None:
    rule = RULES[rule_id]
    assert rule.excerpt_id in registry()
    entry = next(
        e
        for e in yaml.safe_load((ROOT / "regs" / "registry.yaml").read_text())["entries"]
        if e["id"] == rule.excerpt_id
    )
    assert rule.citation == entry["citation"], "the rule's citation must match its excerpt"


def test_a_rule_citing_an_unknown_excerpt_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    bogus = Rule("SNAP.BOGUS", "Bogus", "deduction", "7 CFR 273.99(z)", "REG-273.99-z")
    monkeypatch.setitem(RULES, "SNAP.BOGUS", bogus)
    with pytest.raises(UnknownExcerpt):
        Explanation().add("SNAP.BOGUS", 0)


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_lines_carry_verbatim_excerpts_and_sum_to_the_allotment(case: dict[str, Any]) -> None:
    result = calculate(Household(**case["household"]), Options(**case.get("options", {})))
    excerpts = registry()
    for line in result.lines:
        assert line.excerpt == excerpts[line.excerpt_id]
        assert line.rule and line.label
    if result.status == Status.ELIGIBLE:
        benefit = sum(line.amount_cents for line in result.lines if line.kind == "benefit")
        assert benefit == result.allotment_cents
    else:
        assert all(line.kind != "benefit" for line in result.lines)


def test_regulatory_numbers_are_quoted_from_their_excerpts() -> None:
    data = json.loads((ROOT / "engine" / "params" / "regulatory.json").read_text("utf-8"))
    for name, entry in data["values"].items():
        assert entry["quote"] in registry()[entry["excerpt_id"]], name


def test_cbpp_explanation_matches_the_published_steps() -> None:
    case = next(c for c in GOLDEN if c["id"] == "G01-cbpp-three-person-fy2027")
    result = calculate(Household(**case["household"]))
    amounts = {line.id: line.amount_cents for line in result.lines}
    assert amounts["SNAP.EARNED_DED"] == -35600  # "about $356"
    assert amounts["SNAP.ADJUSTED_INCOME"] == 115400  # "roughly $1,154"
    assert amounts["SNAP.SHELTER_DED"] == -70600  # "$706"
    assert amounts["SNAP.NET_INCOME"] == 44800  # "$448"
    assert amounts["SNAP.NET_30PCT"] == -13500  # CBPP rounds to "about $134"; the rule rounds up
    shelter = next(line for line in result.lines if line.id == "SNAP.SHELTER_DED")
    assert shelter.param == "regulatory.shelter_income_share_percent"  # $706 is under the cap
    assert shelter.rounding and "273.10(e)(1)(ii)(A)" in shelter.rounding


def test_shelter_line_cites_the_cap_only_when_capped() -> None:
    def shelter(elderly: int) -> str | None:
        household = Household(
            fiscal_year=2027, unit_size=2, elderly_or_disabled_members=elderly,
            unearned_income_cents=200000, shelter_costs_cents=180000, assets_cents=0,
        )  # fmt: skip
        line = next(x for x in calculate(household).lines if x.id == "SNAP.SHELTER_DED")
        return line.param

    assert shelter(0) == "fy2027.excess_shelter_cap.contiguous"
    assert shelter(1) == "regulatory.shelter_income_share_percent"
