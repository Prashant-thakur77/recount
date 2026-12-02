"""The engine-vs-reference comparison really detects disagreements, and the corpus is seeded."""

from __future__ import annotations

import shutil
from typing import Any

import pytest

from tools import compare_engines
from tools.corpus import corpus, render


def test_same_seed_gives_identical_corpus() -> None:
    assert render(corpus(7, 200)) == render(corpus(7, 200))
    assert render(corpus(7, 200)) != render(corpus(8, 200))


def test_a_single_changed_outcome_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    records = compare_engines.golden_records()
    honest = [compare_engines.engine_outcome(r) for r in records]
    tampered = [dict(o) for o in honest]
    tampered[0]["allotment_cents"] = (tampered[0]["allotment_cents"] or 0) + 100

    def fake_reference(_: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return tampered

    monkeypatch.setattr(compare_engines, "reference_outcomes", fake_reference)
    agree, disagreements = compare_engines.compare(records)
    assert agree == len(records) - 1
    assert disagreements[0]["record"]["id"] == records[0]["id"]


def test_a_missing_reference_outcome_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    records = compare_engines.golden_records()
    monkeypatch.setattr(compare_engines, "reference_outcomes", lambda _: [])
    agree, disagreements = compare_engines.compare(records)
    assert agree == 0 and len(disagreements) == len(records)


@pytest.mark.skipif(shutil.which("npx") is None, reason="needs Node to run the reference")
def test_engine_and_reference_agree_on_a_small_corpus() -> None:
    generated = corpus(11, 300)
    records = (
        compare_engines.golden_records() + generated + compare_engines.verified_variants(generated)
    )
    agree, disagreements = compare_engines.compare(records)
    assert disagreements == [] and agree == len(records)


def test_corpus_covers_every_size_and_every_unknown_path() -> None:
    records = corpus(20270, 10_000)
    sizes = {r["household"]["unit_size"] for r in records}
    assert sizes == set(range(1, 23))
    assert any(r["household"].get("initial_month") for r in records)
    assert any(r["options"].get("income_rounding") == "state_tanf_procedure" for r in records)
    assert any(r["options"].get("child_support") == "exclusion" for r in records)
    assert any(r["household"].get("program") in ("mfip", "ssi_cap") for r in records)
    assert any(r["household"].get("utilities") == "state_sua" for r in records)


def test_boundary_households_sit_exactly_on_each_limit() -> None:
    from recount_engine import Household, Status, calculate

    from tools.corpus import boundary_households

    outcomes = {
        r["id"]: calculate(Household(**r["household"])).status for r in boundary_households()
    }
    assert len(outcomes) == 120
    for record_id, status in outcomes.items():
        expected = Status.ELIGIBLE if record_id.endswith("-at") else Status.INELIGIBLE
        assert status == expected, record_id


def test_verified_variants_copy_only_homeless_households_with_costs() -> None:
    generated = corpus(20270, 10_000)
    variants = compare_engines.verified_variants(generated)
    by_id = {r["id"]: r for r in generated}
    assert variants
    for variant in variants:
        original = by_id[variant["id"].removesuffix("-verified")]
        assert original["household"]["homeless_shelter_deduction"] is True
        assert original["household"]["shelter_costs_cents"] > 0
        assert variant["household"] == {**original["household"], "shelter_costs_verified": True}
        assert variant["options"] == original["options"]
    assert len(variants) == sum(
        1
        for r in generated
        if r["household"].get("homeless_shelter_deduction")
        and r["household"].get("shelter_costs_cents")
    )
