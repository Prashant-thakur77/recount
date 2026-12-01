"""T-012: the excess shelter deduction is rounded once (found by E1 on QC FY2024)."""

from __future__ import annotations

from recount_engine import Household, Status, calculate

# A QC FY2024 unit (USDA SNAP QC public-use file): one elderly person, gross $1,637, shelter
# costs $1,912, categorically eligible. USDA's constructed values: FSSLTDED $1,193, FSBEN $217.
QC_UNIT = Household(
    fiscal_year=2024,
    unit_size=1,
    elderly_or_disabled_members=1,
    unearned_income_cents=163700,
    shelter_costs_cents=191200,
    assets_cents=0,
    categorically_eligible=True,
)


def test_half_of_income_is_not_rounded_before_subtracting() -> None:
    result = calculate(QC_UNIT)
    shelter = next(line for line in result.lines if line.id == "SNAP.SHELTER_DED")
    # $1,912 - ($1,439 / 2 = $719.50) = $1,192.50 -> $1,193, not $1,912 - $720 = $1,192.
    assert shelter.amount_cents == -119300


def test_the_qc_unit_gets_usdas_benefit() -> None:
    result = calculate(QC_UNIT)
    assert result.status == Status.ELIGIBLE
    assert result.allotment_cents == 21700


def test_rounding_once_never_gives_a_smaller_deduction() -> None:
    """costs - round(half) <= round(costs - half) for whole-dollar costs and income."""
    from recount_engine.money import Exact, round_half_up_to_dollar, subtract

    for adjusted in range(0, 400_000, 100):
        for costs in range(0, 300_000, 3_700):
            half = Exact.percent(adjusted, 50)
            twice = max(0, costs - round_half_up_to_dollar(half))
            over = subtract(Exact(costs), half)
            once = round_half_up_to_dollar(over) if over.numerator > 0 else 0
            assert once >= twice, (adjusted, costs)
