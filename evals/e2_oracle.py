"""E2: do independent implementations agree? Engine vs reference vs an open-source oracle.

    uv run --frozen --group oracle python -m evals.e2_oracle [--seed 20270] [--count 10000]

Runs the Python engine, the TypeScript reference and the open-source microsimulation package
`policyengine-us` (the oracle) on the golden households and the seeded FY2027 corpus, and reports
pairwise agreement on status and monthly allotment in integer cents. Every engine/oracle
disagreement is assigned to a class only when its mechanism reproduces the oracle's allotment
on that row (see `triage`); anything else is reported as unexplained.

The oracle is eval-only. It lives in the `oracle` dependency group and is imported lazily, in
this module only: engine/, api/ and lookback/ never import it (tests/evals/test_e2_oracle.py).

Money crosses into the oracle as float dollars and comes back as float dollars. Both conversions
happen at this boundary only (`oracle_dollars`, `oracle_annual_dollars`, `to_cents`,
`whole_cents`); every amount this module compares or writes is integer cents.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

from recount_engine import Household, Options, Result, Status, calculate
from recount_engine.household import AllotmentArea
from recount_engine.params import load, regulatory

from tools.compare_engines import GOLDEN, golden_records, reference_outcomes
from tools.corpus import PARAMS, corpus, render

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evals" / "results" / "e2.json"
ORACLE_PACKAGE = "policyengine-us"

FISCAL_YEAR = 2027
# January 2027: inside FY2027 (October 2026 to September 2027), after the 1 October COLA, and
# not an initial month. Monthly inputs are set for this month; annual inputs for 2027.
MONTH = "2027-01"
YEAR = "2027"

# Recount's allotment area -> (oracle State code, oracle SNAP region). The non-contiguous areas
# fix their own State. For the 48 States and D.C. the oracle needs one State: Florida, because
# in the oracle's own parameters it applies the federal defaults Recount models (no standard
# medical deduction, child support paid as a deduction rather than a gross-income exclusion, no
# mandatory standard utility allowance, the homeless shelter deduction available, and no State
# minimum benefit or State SNAP formula). `state_checks` re-verifies this on every run.
CONTIGUOUS_STATE = "FL"
AREAS: dict[AllotmentArea, tuple[str, str]] = {
    "contiguous": (CONTIGUOUS_STATE, "CONTIGUOUS_US"),
    "guam": ("GU", "GU"),
    "virgin_islands": ("VI", "VI"),
    "alaska_urban": ("AK", "AK_URBAN"),
    "alaska_rural_1": ("AK", "AK_RURAL_1"),
    "alaska_rural_2": ("AK", "AK_RURAL_2"),
    "hawaii": ("HI", "HI"),
}
ELDERLY_AGE = 70  # 7 CFR 271.2: elderly means 60 or over
ADULT_AGE = 30

# Oracle variables read for every household (amounts), in calculation order, then the tests.
ORACLE_AMOUNTS = (
    "snap_gross_income",
    "snap_earned_income_deduction",
    "snap_standard_deduction",
    "snap_excess_medical_expense_deduction",
    "snap_dependent_care_deduction",
    "snap_child_support_deduction",
    "snap_net_income_pre_shelter",
    "snap_excess_shelter_expense_deduction",
    "snap_utility_allowance",
    "snap_net_income",
    "snap_max_allotment",
    "snap_expected_contribution",
    "snap_min_allotment",
    "snap_if_takes_up",
)
# The oracle rounds these itself, so they must arrive within a tenth of a cent of a cent.
ORACLE_ROUNDED = frozenset({"snap_net_income", "snap_if_takes_up", "snap_max_allotment"})
ORACLE_TESTS = (
    "meets_snap_asset_test",
    "meets_snap_gross_income_test",
    "meets_snap_net_income_test",
    "is_snap_eligible",
)

ASSUMPTIONS = (
    f"Month simulated: {MONTH} (FY2027). Monthly inputs are set for that month; annual oracle "
    f"inputs are set for {YEAR} as 12 times the monthly amount, which the oracle divides by 12.",
    f"The 48 States and D.C. are simulated as {CONTIGUOUS_STATE}; Alaska, Hawaii, Guam and the "
    "Virgin Islands as themselves. The SNAP region, including the Alaska tier, is set directly "
    "from Recount's area.",
    "Earned and unearned income are set as the unit's monthly SNAP earned and unearned income "
    "(snap_earned_income, snap_unearned_income): Recount's inputs are already the countable "
    "totals, so no other programme (SSI, TANF) is computed into income.",
    "Categorical eligibility is set directly (meets_snap_categorical_eligibility). Recount's "
    "'unknown' maps to false: the engine settles such a household only when every test passes, "
    "where categorical eligibility cannot change the result.",
    "Every member counted in Recount's unit size is an eligible household member: "
    "is_snap_excluded_member is set false (Recount does not model students, immigration status "
    "or work rules).",
    f"Elderly or disabled members are aged {ELDERLY_AGE}; the others are adults aged "
    f"{ADULT_AGE}. Medical costs, shelter costs (as rent), child support paid and assets are "
    "put on the first member, who is elderly whenever the unit has an elderly or disabled member.",
    "Health insurance premiums are set to 0 for every member: Recount's medical costs are the "
    "whole out-of-pocket amount, and the oracle would otherwise add an imputed Medicare Part B "
    "premium for each member aged 65 or over (measured in medicare_premium_sensitivity).",
    "Shelter costs map to rent with no separate utility bill, so the oracle grants no utility "
    "allowance (checked: snap_utility_allowance is 0 on every row). Recount's 'actual' utility "
    "costs are already inside shelter costs.",
    "Recount's homeless_shelter_deduction flag maps to is_homeless = true; the oracle decides "
    "the deduction from that and the shelter costs.",
    "Unknown assets map to 0; the engine settles such a household only when it is categorically "
    "eligible, where the asset test does not apply.",
    "Households the engine (or the reference) returns INCONCLUSIVE are not compared with the "
    "oracle: the oracle would have to guess the State option the engine refuses to guess.",
)


# ---------------------------------------------------------------------------------------------
# Money at the oracle boundary


class OracleValueError(ValueError):
    """An oracle amount that cannot be turned into integer cents without guessing."""


def oracle_dollars(cents: int) -> float:
    """Integer cents as the float dollars the oracle takes (a monthly or stock amount)."""
    return cents / 100


def oracle_annual_dollars(cents: int) -> float:
    """Monthly integer cents as the oracle's annual float dollars: 12 times the month."""
    return (cents * 12) / 100


def to_cents(value: float) -> int:
    """Oracle float dollars to integer cents, rounded half up to the nearest cent.

    The oracle computes in single-precision floats (355.80 arrives as 355.8000183), and its
    unrounded intermediates can hold fractions of a cent (20% of $2,309.37 is $461.874). Those
    are reported to the nearest cent; `whole_cents` is the strict form for rounded amounts.
    """
    if not math.isfinite(value):
        raise OracleValueError(f"oracle returned a non-finite amount: {value!r}")
    if value < 0:
        raise OracleValueError(f"oracle returned a negative amount: {value!r}")
    exact = Decimal(value) * 100  # Decimal(float) is exact, so this is the only rounding
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def whole_cents(value: float) -> int:
    """Like `to_cents`, but refuses an amount more than a tenth of a cent from a whole cent."""
    cents = to_cents(value)
    if abs(Decimal(value) * 100 - cents) > Decimal("0.1"):
        raise OracleValueError(f"oracle amount {value!r} is not within 0.1 cent of a cent")
    return cents


# ---------------------------------------------------------------------------------------------
# Mapping a Recount household to an oracle situation


def unmappable(household: Household, options: Options) -> str | None:
    """Why a household cannot be given to the oracle without guessing, or None."""
    if household.fiscal_year != FISCAL_YEAR:
        return f"fiscal year {household.fiscal_year}: E2 simulates FY{FISCAL_YEAR} only"
    if household.program != "regular":
        return f"{household.program} units follow a State formula"
    if household.utilities != "actual":
        return "the State standard utility allowance amount is not modelled"
    if household.initial_month:
        return "initial months are prorated"
    if options.income_rounding != "whole_dollars":
        return "State TANF income rounding"
    if household.child_support_paid_cents and options.child_support != "deduction":
        return "child support exclusion, or the State option is unknown"
    return None


def situation(
    records: list[tuple[str, Household]],
    *,
    impute_premiums: bool = False,
    state_code: str | None = None,
) -> dict[str, Any]:
    """One oracle situation holding every household, with entity names prefixed by record id.

    `impute_premiums=True` leaves the oracle's Medicare Part B premium imputation on; it is used
    only to measure that assumption's effect. `state_code` puts every household in that State
    instead of its area's; it is used only to probe the oracle's State code (`state_formula`).
    """
    groups: dict[str, dict[str, Any]] = {
        "people": {},
        "tax_units": {},
        "families": {},
        "marital_units": {},
        "spm_units": {},
        "households": {},
    }
    for key, household in records:
        state, region = AREAS[household.area]
        state = state_code or state
        members = [f"{key}/p{index}" for index in range(household.unit_size)]
        for index, person in enumerate(members):
            elderly = index < household.elderly_or_disabled_members
            groups["people"][person] = {
                "age": {YEAR: ELDERLY_AGE if elderly else ADULT_AGE},
                "is_snap_excluded_member": {MONTH: False},
            }
            if not impute_premiums:
                groups["people"][person]["medical_expense_health_insurance_premiums"] = {YEAR: 0}
            groups["marital_units"][f"{person}/m"] = {"members": [person]}
        groups["people"][members[0]].update(
            {
                "rent": {YEAR: oracle_annual_dollars(household.shelter_costs_cents)},
                "other_medical_expenses": {
                    YEAR: oracle_annual_dollars(household.medical_expenses_cents)
                },
                "child_support_expense": {
                    YEAR: oracle_annual_dollars(household.child_support_paid_cents)
                },
                "bank_account_assets": {YEAR: oracle_dollars(household.assets_cents or 0)},
            }
        )
        groups["tax_units"][f"{key}/t"] = {"members": members}
        groups["families"][f"{key}/f"] = {"members": members}
        groups["spm_units"][f"{key}/s"] = {
            "members": members,
            "snap_earned_income": {MONTH: oracle_dollars(household.earned_income_cents)},
            "snap_unearned_income": {MONTH: oracle_dollars(household.unearned_income_cents)},
            "childcare_expenses": {YEAR: oracle_annual_dollars(household.dependent_care_cents)},
            "meets_snap_categorical_eligibility": {MONTH: household.categorically_eligible is True},
        }
        groups["households"][f"{key}/h"] = {
            "members": members,
            "state_code": {YEAR: state},
            "snap_region": {YEAR: region},
            "is_homeless": {YEAR: household.homeless_shelter_deduction},
        }
    return groups


# ---------------------------------------------------------------------------------------------
# Running the oracle (needs the `oracle` dependency group)


def oracle_version() -> dict[str, str]:
    return {
        "package": ORACLE_PACKAGE,
        "version": importlib.metadata.version(ORACLE_PACKAGE),
        "policyengine-core": importlib.metadata.version("policyengine-core"),
        "python": platform.python_version(),
    }


def run_oracle(
    records: list[tuple[str, Household]], *, impute_premiums: bool = False, batch: int = 1000
) -> dict[str, dict[str, Any]]:
    """Oracle amounts in integer cents, and its test results, for each record id."""
    from policyengine_us import Simulation  # eval-only: the oracle group

    rows: dict[str, dict[str, Any]] = {}
    for start in range(0, len(records), batch):
        chunk = records[start : start + batch]
        simulation = Simulation(situation=situation(chunk, impute_premiums=impute_premiums))
        amounts = {name: simulation.calculate(name, MONTH).tolist() for name in ORACLE_AMOUNTS}
        tests = {name: simulation.calculate(name, MONTH).tolist() for name in ORACLE_TESTS}
        for index, (key, _) in enumerate(chunk):
            row: dict[str, Any] = {}
            for name in ORACLE_AMOUNTS:
                convert = whole_cents if name in ORACLE_ROUNDED else to_cents
                row[name] = convert(float(amounts[name][index]))
            row.update({name: bool(tests[name][index]) for name in ORACLE_TESTS})
            rows[key] = row
    return rows


def _probe_records(state: str) -> list[tuple[str, Household]]:
    """Households to run through the oracle in `state`: units of one and two people, with and
    without an elderly member, at zero income (eligible, so a State add-on would be paid) and at
    an income where the minimum benefit is in play. States Recount does not simulate on their
    own get the contiguous area."""
    areas = [area for area, (code, _) in AREAS.items() if code == state] or ["contiguous"]
    records: list[tuple[str, Household]] = []
    for area in areas:
        for size in (1, 2):
            for elderly in (0, 1):
                for earned in (0, 150_000):
                    key = f"probe-{state}-{area}-{size}-{elderly}-{earned}"
                    household = Household(
                        fiscal_year=FISCAL_YEAR,
                        area=area,
                        unit_size=size,
                        elderly_or_disabled_members=elderly,
                        earned_income_cents=earned,
                        assets_cents=0,
                    )
                    records.append((key, household))
    return records


def _traced_formulas(simulation: Any) -> set[str]:
    """Names of the oracle variables whose formula ran in a traced simulation."""
    ran: set[str] = set()
    stack = list(simulation.tracer.trees)
    while stack:
        node = stack.pop()
        if node.formula_ran:
            ran.add(node.name)
        stack.extend(node.children)
    return ran


def state_formula(state: str) -> dict[str, Any]:
    """Whether the oracle applies State-specific SNAP code to households in `state`.

    Observed from the oracle itself, on `_probe_records` households placed in `state`, by three
    signals: a State SNAP variable of that State (named `<state>_..snap..`) whose formula ran
    while computing the amounts and tests E2 reads; a minimum allotment that differs from the
    federal minimum computed from the oracle's own federal parameters; and an allotment that
    differs from the normal allotment (a State add-on or an emergency allotment).
    """
    from policyengine_us import Simulation  # eval-only: the oracle group
    from policyengine_us.system import system

    records = _probe_records(state)
    simulation = Simulation(situation=situation(records, state_code=state))
    simulation.trace = True
    for name in (*ORACLE_AMOUNTS, *ORACLE_TESTS, "snap_normal_allotment"):
        simulation.calculate(name, MONTH)
    prefix = f"{state.lower()}_"
    state_code = sorted(
        name for name in _traced_formulas(simulation) if name.startswith(prefix) and "snap" in name
    )

    snap = system.parameters(f"{MONTH}-01").gov.usda.snap
    minimum = snap.min_allotment
    oracle_minimum = simulation.calculate("snap_min_allotment", MONTH).tolist()
    takes_up = simulation.calculate("snap_if_takes_up", MONTH).tolist()
    normal = simulation.calculate("snap_normal_allotment", MONTH).tolist()
    minimum_differs: list[str] = []
    allotment_differs: list[str] = []
    for index, (key, household) in enumerate(records):
        region = AREAS[household.area][1]
        relevant = float(
            snap.max_allotment.main[region][str(minimum.relevant_max_allotment_household_size)]
        )
        federal = round(float(minimum.rate) * relevant) + float(
            minimum.published_adjustment[region]
        )
        if household.unit_size > minimum.maximum_household_size:
            federal = 0.0
        if to_cents(float(oracle_minimum[index])) != to_cents(federal):
            minimum_differs.append(key)
        if to_cents(float(takes_up[index])) != to_cents(float(normal[index])):
            allotment_differs.append(key)
    return {
        "state_snap_formulas_run": state_code,
        "minimum_allotment_differs": minimum_differs,
        "allotment_differs_from_normal": allotment_differs,
        "state_formula": bool(state_code or minimum_differs or allotment_differs),
    }


def state_checks() -> dict[str, Any]:
    """The oracle's State options for each simulated State, against Recount's federal defaults.

    Every value is read from the oracle: the deduction options from its parameters, and
    `state_formula` from running its formulas on probe households in that State.
    """
    from policyengine_us.system import system  # eval-only: the oracle group

    deductions = system.parameters(f"{MONTH}-01").gov.usda.snap.income.deductions
    expected = {
        "standard_medical_deduction_cents": 0,
        "child_support_excluded_from_gross": False,
        "always_standard_utility_allowance": False,
        "homeless_deduction_available": True,
        "state_formula": False,
    }
    checks: dict[str, Any] = {}
    for state in sorted({state for state, _ in AREAS.values()}):
        observed = {
            "standard_medical_deduction_cents": to_cents(
                float(deductions.excess_medical_expense.standard[state])
            ),
            "child_support_excluded_from_gross": bool(deductions.child_support[state]),
            "always_standard_utility_allowance": bool(deductions.utility.always_standard[state]),
            "homeless_deduction_available": bool(
                deductions.excess_shelter_expense.homeless.available[state]
            ),
            "state_formula": state_formula(state)["state_formula"],
        }
        checks[state] = {"observed": observed, "matches_federal_defaults": observed == expected}
    return checks


def _sized(table: dict[str, Any], size: int) -> int:
    by_size: list[int] = table["by_size"]
    if size <= len(by_size):
        return by_size[size - 1]
    return by_size[-1] + (size - len(by_size)) * int(table["each_additional"])


# Recount's income and deduction areas -> the oracle's keys.
DEDUCTION_GROUPS: dict[str, tuple[str, str, AllotmentArea]] = {
    "contiguous": ("CONTIGUOUS_US", "CONTIGUOUS_US", "contiguous"),
    "alaska": ("AK", "AK_URBAN", "alaska_urban"),
    "hawaii": ("HI", "HI", "hawaii"),
    "guam": ("GU", "GU", "guam"),
    "virgin_islands": ("VI", "VI", "virgin_islands"),
}


def parameter_comparison() -> dict[str, Any]:
    """The FY2027 values the oracle holds beside Recount's COLA memo values, in cents.

    Income limits are read through the oracle's own income-standard function on probe
    households, because the oracle derives them from the poverty guidelines.
    """
    from policyengine_core.periods import period as oracle_period
    from policyengine_us import Simulation
    from policyengine_us.system import system
    from policyengine_us.variables.gov.usda.snap.income.snap_income_standard_helpers import (
        snap_monthly_income_standard,
    )

    params = load(FISCAL_YEAR)
    snap = system.parameters(f"{MONTH}-01").gov.usda.snap
    deductions = snap.income.deductions
    rows: list[dict[str, Any]] = []

    def add(name: str, recount_cents: int, oracle_value: float) -> None:
        rows.append({"parameter": name, "recount": recount_cents, "oracle": to_cents(oracle_value)})

    for area, (_, region) in AREAS.items():
        allotments = snap.max_allotment
        for size in (*range(1, 9), 9, 17, 18, 22):
            main = float(allotments.main[region][str(min(size, 8))])
            extra = max(0, size - 8) * float(allotments.additional[region])
            oracle_max = min(main + extra, float(allotments.cap[region]))
            recount_max = params.max_allotment(area, size).cents
            add(f"max_allotment.{area}.size_{size}", recount_max, oracle_max)
        minimum, _ = params.minimum_benefit(area)
        one_person = float(allotments.main[region]["1"])
        oracle_min = round(float(snap.min_allotment.rate) * one_person) + float(
            snap.min_allotment.published_adjustment[region]
        )
        add(f"minimum_benefit.{area}", minimum.cents, oracle_min)
    for group, (state_group, region, area) in DEDUCTION_GROUPS.items():
        for size in range(1, 7):
            add(
                f"standard_deduction.{group}.size_{size}",
                params.standard_deduction(area, size).cents,
                float(deductions.standard[state_group][str(size)]),
            )
        add(
            f"excess_shelter_cap.{group}",
            params.area_amount("excess_shelter_cap", area).cents,
            float(deductions.excess_shelter_expense.cap[region]),
        )
    add(
        "homeless_shelter_deduction",
        params.area_amount("homeless_shelter_deduction", "contiguous").cents,
        float(deductions.excess_shelter_expense.homeless.deduction),
    )
    add(
        "asset_limit.general",
        params.asset_limit(False).cents,
        float(snap.asset_test.limit.standard),
    )
    add(
        "asset_limit.elderly_or_disabled",
        params.asset_limit(True).cents,
        float(snap.asset_test.limit.elderly_disabled),
    )
    rules = regulatory()
    add(
        "medical_deduction_threshold",
        rules.medical_deduction_threshold_cents,
        float(deductions.excess_medical_expense.disregard),
    )
    shelter = deductions.excess_shelter_expense
    percents = {
        "earned_income_deduction_percent": (
            rules.earned_income_deduction_percent,
            deductions.earned_income,
        ),
        "shelter_income_share_percent": (
            rules.shelter_income_share_percent,
            shelter.income_share_disregard,
        ),
        "net_income_contribution_percent": (
            rules.net_income_contribution_percent,
            snap.expected_contribution,
        ),
    }
    for name, (recount_percent, oracle_rate) in percents.items():
        oracle_percent = float(Decimal(str(float(oracle_rate))) * 100)
        rows.append({"parameter": name, "recount": recount_percent, "oracle": oracle_percent})

    probes: list[tuple[str, Household]] = []
    for group in ("contiguous", "alaska", "hawaii"):
        area = DEDUCTION_GROUPS[group][2]
        for size in range(1, 11):
            household = Household(fiscal_year=FISCAL_YEAR, area=area, unit_size=size)
            probes.append((f"{group}-{size}", household))
    simulation = Simulation(situation=situation(probes))
    population = simulation.populations["spm_unit"]
    when = oracle_period(MONTH)
    parameters = simulation.tax_benefit_system.parameters
    limit = parameters(when).gov.usda.snap.income.limit
    gross = snap_monthly_income_standard(population, when, parameters, limit.gross)
    net = snap_monthly_income_standard(population, when, parameters, limit.net)
    table = params.data["income_limits"]
    for index, (key, _) in enumerate(probes):
        group, size_text = key.split("-")
        size = int(size_text)
        recount_gross = _sized(table["gross_130_percent"]["areas"][group], size)
        recount_net = _sized(table["net_100_percent"]["areas"][group], size)
        add(f"income_limit.gross_130.{group}.size_{size}", recount_gross, float(gross[index]))
        add(f"income_limit.net_100.{group}.size_{size}", recount_net, float(net[index]))
    differing = [row for row in rows if row["recount"] != row["oracle"]]
    return {
        "instant": f"{MONTH}-01",
        "unit": "cents, except the three *_percent rows (percent)",
        "compared": len(rows),
        "differing": len(differing),
        "differences": differing,
        "values": rows,
    }


# ---------------------------------------------------------------------------------------------
# Re-derivation: the mechanism check used by triage (pure integer and fraction arithmetic)

Rounding = Literal["each_step", "once", "cents_then_dollar"]
Homeless = Literal["flag", "oracle"]
ENGINE_CONFIG: tuple[Rounding, Homeless] = ("each_step", "flag")
ORACLE_CONFIG: tuple[Rounding, Homeless] = ("cents_then_dollar", "oracle")


def _dollar_half_up(cents: Fraction) -> int:
    """7 CFR 273.10(e)(1)(ii)(A): whole dollars, 1-49 cents down, 50-99 up, in cents."""
    return math.floor(cents / 100 + Fraction(1, 2)) * 100


def _cent_half_even(cents: Fraction) -> int:
    """The nearest whole cent, ties to even (how the oracle's numpy round treats a tie)."""
    return round(cents)


def rederive(
    household: Household, options: Options, rounding: Rounding, homeless: Homeless
) -> dict[str, Any]:
    """Status, net income and allotment under one choice of each modelling difference.

    `ENGINE_CONFIG` follows the engine: whole-dollar rounding of each income and deduction
    step, and the homeless flag replacing the shelter deduction, except that a homeless unit
    with verified shelter costs is computed both ways and gets actual costs when they pay a
    strictly higher allotment (7 CFR 273.9(d)(6)(i), as engine/recount_engine/calculate.py
    does; a tie keeps the homeless deduction). `ORACLE_CONFIG` follows the
    oracle: exact cents to net income, rounded to the cent and then to the dollar, and the
    homeless deduction only when the unit has shelter costs and it beats the excess shelter
    deduction. `evaluate` checks that each configuration reproduces its own side on every row,
    so a triage class is named only when changing that one choice reproduces the other side.
    Parameter values are Recount's; `parameter_comparison` shows the oracle's are the same.
    """
    if (
        homeless == "flag"
        and household.homeless_shelter_deduction
        and household.shelter_costs_cents > 0
        and household.shelter_costs_verified is True
    ):
        flagged = _rederive_one(household, options, rounding, homeless)
        unflagged = household.model_copy(update={"homeless_shelter_deduction": False})
        actual = _rederive_one(unflagged, options, rounding, homeless)
        paid = flagged["allotment_cents"] if flagged["status"] == "ELIGIBLE" else 0
        if actual["status"] == "ELIGIBLE" and actual["allotment_cents"] > paid:
            return actual
        return flagged
    return _rederive_one(household, options, rounding, homeless)


def _rederive_one(
    household: Household, options: Options, rounding: Rounding, homeless: Homeless
) -> dict[str, Any]:
    """One pass of `rederive`'s arithmetic with the shelter choice the household states."""
    params = load(FISCAL_YEAR)
    rules = regulatory()
    area, size = household.area, household.unit_size
    elderly = household.has_elderly_or_disabled()
    step: Callable[[Fraction], Fraction] = (
        (lambda amount: Fraction(_dollar_half_up(amount)))
        if rounding == "each_step"
        else (lambda amount: amount)
    )

    earned = step(Fraction(household.earned_income_cents))
    gross = earned + step(Fraction(household.unearned_income_cents))
    earned_deduction = step(earned * rules.earned_income_deduction_percent / 100)
    standard = params.standard_deduction(area, size).cents
    medical = Fraction(0)
    if elderly:
        over = household.medical_expenses_cents - rules.medical_deduction_threshold_cents
        medical = step(Fraction(max(0, over)))
    dependent_care = step(Fraction(household.dependent_care_cents))
    child_support = Fraction(0)
    if options.child_support == "deduction":
        child_support = step(Fraction(household.child_support_paid_cents))
    homeless_amount = params.area_amount("homeless_shelter_deduction", area).cents
    flag_homeless = homeless == "flag" and household.homeless_shelter_deduction
    before = gross - earned_deduction - standard - medical - dependent_care - child_support
    if flag_homeless:
        before -= homeless_amount
    adjusted = step(max(Fraction(0), before))

    shelter = Fraction(0)
    costs = household.shelter_costs_cents
    if costs and not flag_homeless:
        half = adjusted * rules.shelter_income_share_percent / 100
        excess = costs - half
        excess = step(excess) if excess > 0 else Fraction(0)
        cap = params.area_amount("excess_shelter_cap", area).cents
        shelter = excess if elderly else min(excess, Fraction(cap))
    if homeless == "oracle" and household.homeless_shelter_deduction and costs:
        shelter = max(shelter, Fraction(homeless_amount))
    exact_net = max(Fraction(0), adjusted - shelter)
    if rounding == "cents_then_dollar":
        net = _dollar_half_up(Fraction(_cent_half_even(exact_net)))
    else:
        net = _dollar_half_up(exact_net)

    eligible = True
    if household.categorically_eligible is not True:
        assets = household.assets_cents or 0
        eligible = assets <= params.asset_limit(elderly).cents
        if not elderly:
            eligible &= gross <= params.income_limit("gross", area, size).cents
        eligible &= net <= params.income_limit("net", area, size).cents
    if not eligible:
        return {"status": "INELIGIBLE", "allotment_cents": 0, "net_income_cents": net}

    maximum = params.max_allotment(area, size).cents
    share = Fraction(net * rules.net_income_contribution_percent, 100)
    # The oracle always rounds 30% of net income up. With a whole-dollar net income and maximum
    # the two federal options give the same allotment, so the engine's option is used for both.
    if options.net_30pct_rounding == "round_allotment_down":
        amount = math.floor((maximum - share) / 100) * 100
    else:
        amount = maximum - math.ceil(share / 100) * 100
    amount = max(0, amount)
    minimum, max_unit_size = params.minimum_benefit(area)
    if size <= max_unit_size:
        amount = max(amount, minimum.cents)
    return {"status": "ELIGIBLE", "allotment_cents": amount, "net_income_cents": net}


# ---------------------------------------------------------------------------------------------
# Triage

HOMELESS_NO_COSTS = "homeless deduction: oracle requires shelter costs (none entered)"
HOMELESS_HIGHER_COSTS = "homeless deduction: oracle takes the higher excess shelter deduction"
ROUNDING = "rounding granularity: engine rounds each step, oracle rounds once at net income"
CENTS_FIRST = "oracle rounds sub-cent net income to the cent before the dollar"
COMBINED = "homeless deduction and rounding granularity together"

# Each class: the single change to the engine's configuration that must reproduce the oracle.
CANDIDATES: tuple[tuple[str, tuple[Rounding, Homeless]], ...] = (
    ("homeless", ("each_step", "oracle")),
    (ROUNDING, ("once", "flag")),
    (CENTS_FIRST, ("cents_then_dollar", "flag")),
    (COMBINED, ("once", "oracle")),
    (COMBINED, ("cents_then_dollar", "oracle")),
)


def line(result: Result, line_id: str) -> int:
    """The size of an engine explanation line, in cents (0 when the line is absent)."""
    return next((abs(x.amount_cents) for x in result.lines if x.id == line_id), 0)


# Calculation steps in order: (name, engine explanation lines, oracle variable).
STEPS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("gross income", ("SNAP.GROSS_INCOME",), "snap_gross_income"),
    ("earned income deduction", ("SNAP.EARNED_DED",), "snap_earned_income_deduction"),
    ("standard deduction", ("SNAP.STD_DED",), "snap_standard_deduction"),
    ("medical deduction", ("SNAP.MEDICAL_DED",), "snap_excess_medical_expense_deduction"),
    ("dependent care deduction", ("SNAP.DEPENDENT_CARE_DED",), "snap_dependent_care_deduction"),
    ("child support deduction", ("SNAP.CHILD_SUPPORT_DED",), "snap_child_support_deduction"),
    (
        "shelter or homeless deduction",
        ("SNAP.SHELTER_DED", "SNAP.HOMELESS_DED"),
        "snap_excess_shelter_expense_deduction",
    ),
    ("net income", ("SNAP.NET_INCOME",), "snap_net_income"),
    ("maximum allotment", ("SNAP.MAX_ALLOTMENT",), "snap_max_allotment"),
)


def first_difference(result: Result, row: dict[str, Any]) -> str:
    """The first calculation step where the engine's line and the oracle's variable differ."""
    for name, line_ids, variable in STEPS:
        if sum(line(result, line_id) for line_id in line_ids) != row[variable]:
            return name
    return "benefit step (30% of net income, minimum benefit or floor)"


def triage(household: Household, options: Options, result: Result, row: dict[str, Any]) -> str:
    """The class of one engine/oracle disagreement, named only when its mechanism is checked.

    A class is the single modelling change that, applied to the engine's own arithmetic,
    reproduces the oracle's status and allotment on this row exactly. If the re-derivation
    does not reproduce both sides first, or no single change explains the row, it is
    `unexplained` with the first step where the two differ.
    """
    oracle = oracle_outcome(row)
    if agrees(engine_outcome(result), oracle):
        raise ValueError("triage is for disagreements: the engine and the oracle agree here")
    step = first_difference(result, row)
    if not reproduces(rederive(household, options, *ENGINE_CONFIG), engine_outcome(result)):
        return f"unexplained: re-derivation does not reproduce the engine ({step})"
    if not reproduces(rederive(household, options, *ORACLE_CONFIG), oracle):
        return f"unexplained: re-derivation does not reproduce the oracle ({step})"
    for name, config in CANDIDATES:
        if config[1] == "oracle" and not household.homeless_shelter_deduction:
            continue  # the homeless rule cannot explain a household without the flag
        if reproduces(rederive(household, options, *config), oracle):
            if name != "homeless":
                return name
            return HOMELESS_HIGHER_COSTS if household.shelter_costs_cents else HOMELESS_NO_COSTS
    return f"unexplained: {step}"


# ---------------------------------------------------------------------------------------------
# Comparing


def engine_outcome(result: Result) -> dict[str, Any]:
    net = next((x.amount_cents for x in result.lines if x.id == "SNAP.NET_INCOME"), None)
    return {
        "status": result.status.value,
        "allotment_cents": result.allotment_cents,
        "net_income_cents": net if result.status == Status.ELIGIBLE else None,
    }


def oracle_outcome(row: dict[str, Any]) -> dict[str, Any]:
    eligible = bool(row["is_snap_eligible"])
    return {
        "status": "ELIGIBLE" if eligible else "INELIGIBLE",
        "allotment_cents": row["snap_if_takes_up"] if eligible else 0,
        "net_income_cents": row["snap_net_income"] if eligible else None,
    }


def agrees(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The E2 agreement test: the same status and the same allotment, to the cent."""
    return bool(a["status"] == b["status"] and a["allotment_cents"] == b["allotment_cents"])


def reproduces(derived: dict[str, Any], side: dict[str, Any]) -> bool:
    """A re-derivation reproduces a side: same status and allotment and, when eligible, the
    same net income. Stricter than `agrees`, so a mechanism that lands on the right allotment
    through different arithmetic is not accepted."""
    if not agrees(derived, side):
        return False
    return bool(
        side["status"] != "ELIGIBLE" or derived["net_income_cents"] == side["net_income_cents"]
    )


@dataclass
class Pair:
    compared: int = 0
    agree: int = 0
    not_compared: int = 0
    not_mapped: int = 0
    disagreements: list[str] = field(default_factory=list)

    def add(self, same: bool, key: str) -> None:
        self.compared += 1
        if same:
            self.agree += 1
        else:
            self.disagreements.append(key)

    def report(self) -> dict[str, Any]:
        return {
            "compared": self.compared,
            "agree": self.agree,
            "disagree": self.compared - self.agree,
            "agreement_rate": round(self.agree / self.compared, 6) if self.compared else None,
            "not_compared_inconclusive": self.not_compared,
            "not_compared_unmappable": self.not_mapped,
            "first_disagreements": self.disagreements[:10],
        }


@dataclass
class ClassStats:
    rows: int = 0
    status_differs: int = 0
    oracle_higher: int = 0
    engine_higher: int = 0
    total_difference_cents: int = 0
    largest_difference_cents: int = 0
    with_shelter_costs: int = 0
    populations: Counter[str] = field(default_factory=Counter)
    examples: list[dict[str, Any]] = field(default_factory=list)

    def add(
        self, population: str, household: Household, engine: dict[str, Any], oracle: dict[str, Any]
    ) -> None:
        self.rows += 1
        self.with_shelter_costs += household.shelter_costs_cents > 0
        self.populations[population] += 1
        self.status_differs += engine["status"] != oracle["status"]
        difference = oracle["allotment_cents"] - engine["allotment_cents"]
        self.oracle_higher += difference > 0
        self.engine_higher += difference < 0
        self.total_difference_cents += difference
        self.largest_difference_cents = max(self.largest_difference_cents, abs(difference))

    def report(self) -> dict[str, Any]:
        return {
            "rows": self.rows,
            "by_population": dict(self.populations),
            "status_differs": self.status_differs,
            "oracle_allotment_higher": self.oracle_higher,
            "engine_allotment_higher": self.engine_higher,
            "net_difference_cents_oracle_minus_engine": self.total_difference_cents,
            "largest_absolute_difference_cents": self.largest_difference_cents,
            "rows_with_shelter_costs": self.with_shelter_costs,
            "examples": self.examples,
        }


def _example(
    key: str, record: dict[str, Any], result: Result, row: dict[str, Any]
) -> dict[str, Any]:
    household, options = Household(**record["household"]), Options(**record["options"])
    return {
        "id": key,
        "household": record["household"],
        "options": record["options"],
        "engine": engine_outcome(result),
        "oracle": oracle_outcome(row),
        "engine_lines": [
            {"id": x.id, "excerpt_id": x.excerpt_id, "amount_cents": x.amount_cents, "note": x.note}
            for x in result.lines
        ],
        "oracle_values": row,
        "rederived": {
            f"{rounding}/{homeless}": rederive(household, options, rounding, homeless)
            for rounding, homeless in (ENGINE_CONFIG, ORACLE_CONFIG, *(c for _, c in CANDIDATES))
        },
    }


def medicare_premium_sensitivity(
    records: list[tuple[str, Household]], baseline: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """How many compared rows the oracle's Medicare Part B premium imputation would change."""
    elderly = [(key, h) for key, h in records if h.elderly_or_disabled_members]
    imputed = run_oracle(elderly, impute_premiums=True)
    changed = [
        key
        for key, _ in elderly
        if not agrees(oracle_outcome(imputed[key]), oracle_outcome(baseline[key]))
    ]
    medical = [
        imputed[key]["snap_excess_medical_expense_deduction"]
        - baseline[key]["snap_excess_medical_expense_deduction"]
        for key, _ in elderly
    ]
    return {
        "rows_with_elderly_or_disabled_member": len(elderly),
        "rows_whose_oracle_result_would_change": len(changed),
        "largest_medical_deduction_increase_cents": max(medical, default=0),
        "first_changed": changed[:10],
    }


def evaluate(seed: int, count: int) -> dict[str, Any]:
    golden = golden_records()
    generated = corpus(seed, count)
    populations = {"golden": golden, "corpus": generated}
    everything = golden + generated

    inputs: dict[str, tuple[Household, Options]] = {}
    results: dict[str, Result] = {}
    for record in everything:
        household = Household(**record["household"])
        options = Options(**record["options"])
        inputs[record["id"]] = (household, options)
        results[record["id"]] = calculate(household, options)
    reference = {o["id"]: o for o in reference_outcomes(everything)}

    to_oracle: list[tuple[str, Household]] = []
    unmapped: Counter[str] = Counter()
    for record in everything:
        key = record["id"]
        household, options = inputs[key]
        if (
            results[key].status == Status.INCONCLUSIVE
            and reference[key]["status"] == "INCONCLUSIVE"
        ):
            continue
        reason = unmappable(household, options)
        if reason:
            unmapped[reason] += 1
            continue
        to_oracle.append((key, household))
    oracle_rows = run_oracle(to_oracle)

    report: dict[str, Any] = {}
    classes: dict[str, ClassStats] = {}
    rederived = {"engine": 0, "oracle": 0, "rows": 0}
    utility_rows = 0
    for population, records in populations.items():
        pairs = {"engine_reference": Pair(), "engine_oracle": Pair(), "reference_oracle": Pair()}
        inconclusive: Counter[str] = Counter()
        for record in records:
            key = record["id"]
            household, options = inputs[key]
            mine = engine_outcome(results[key])
            theirs = {
                k: reference[key][k] for k in ("status", "allotment_cents", "net_income_cents")
            }
            # Stricter than `agrees`: net income must match too (the SPEC's engine = reference).
            pairs["engine_reference"].add(mine == theirs, key)
            row = oracle_rows.get(key)
            oracle = oracle_outcome(row) if row is not None else None
            for name, side in (("engine_oracle", mine), ("reference_oracle", theirs)):
                if side["status"] == "INCONCLUSIVE":
                    pairs[name].not_compared += 1
                elif oracle is None:
                    pairs[name].not_mapped += 1
                else:
                    pairs[name].add(agrees(side, oracle), key)
            if mine["status"] == "INCONCLUSIVE":
                inconclusive[results[key].inconclusive_reasons[0].split(":")[0]] += 1
            if row is None or oracle is None or mine["status"] == "INCONCLUSIVE":
                continue
            utility_rows += row["snap_utility_allowance"] != 0
            rederived["rows"] += 1
            rederived["engine"] += reproduces(rederive(household, options, *ENGINE_CONFIG), mine)
            rederived["oracle"] += reproduces(rederive(household, options, *ORACLE_CONFIG), oracle)
            if agrees(mine, oracle):
                continue
            why = triage(household, options, results[key], row)
            stats = classes.setdefault(why, ClassStats())
            stats.add(population, household, mine, oracle)
            first_status_change = mine["status"] != oracle["status"] and not any(
                example["engine"]["status"] != example["oracle"]["status"]
                for example in stats.examples
            )
            if len(stats.examples) < 3 or population == "golden" or first_status_change:
                stats.examples.append(_example(key, record, results[key], row))
        report[population] = {name: pair.report() for name, pair in pairs.items()}
        report[population]["engine_inconclusive_reasons"] = dict(inconclusive.most_common())
        report[population]["reference_oracle_disagrees_on_the_same_rows"] = (
            pairs["engine_oracle"].disagreements == pairs["reference_oracle"].disagreements
        )

    ordered = sorted(classes.items(), key=lambda item: -item[1].rows)
    return {
        "eval": "E2",
        "question": "Do the engine, the TypeScript reference and an open-source oracle agree?",
        "agreement_test": {
            "engine_reference": "same status, allotment and net income (as tools.compare_engines "
            "and the CI engine-vs-reference job), so this pair is held to the stricter test",
            "engine_oracle": "same status and the same monthly allotment, to the cent",
            "reference_oracle": "same status and the same monthly allotment, to the cent",
        },
        "oracle": oracle_version(),
        "month": MONTH,
        "fiscal_year": FISCAL_YEAR,
        "states": {area: {"state": s, "snap_region": r} for area, (s, r) in AREAS.items()},
        "assumptions": list(ASSUMPTIONS),
        "inputs": {
            "seed": seed,
            "corpus_count": count,
            "boundary_count": len(generated) - count,
            "golden_count": len(golden),
            "corpus_sha256": hashlib.sha256(render(generated)).hexdigest(),
            "golden_sha256": hashlib.sha256(GOLDEN.read_bytes()).hexdigest(),
            "params_sha256": hashlib.sha256(PARAMS.read_bytes()).hexdigest(),
        },
        "unmappable": dict(unmapped.most_common()),
        "results": report,
        "rederivation_check": {
            "rows": rederived["rows"],
            "engine_config_reproduces_engine": rederived["engine"],
            "oracle_config_reproduces_oracle": rederived["oracle"],
        },
        "rows_with_oracle_utility_allowance": utility_rows,
        "engine_oracle_classes": {name: stats.report() for name, stats in ordered},
        "medicare_premium_sensitivity": medicare_premium_sensitivity(to_oracle, oracle_rows),
    }


def headline(report: dict[str, Any]) -> list[dict[str, Any]]:
    """The numbers to quote in a sentence, each copied from the report's own fields."""
    golden, generated = report["results"]["golden"], report["results"]["corpus"]
    classes = report["engine_oracle_classes"]
    unexplained = sum(v["rows"] for k, v in classes.items() if k.startswith("unexplained"))
    engine_reference = generated["engine_reference"]["agreement_rate"]
    golden_engine_reference = golden["engine_reference"]["agreement_rate"]
    return [
        {
            "label": "Engine = reference agreement, seeded corpus",
            "value": engine_reference,
            "unit": "rate",
            "target": 1.0,
            "met": engine_reference == 1.0,
        },
        {
            "label": "Engine = reference agreement, golden households",
            "value": golden_engine_reference,
            "unit": "rate",
            "target": 1.0,
            "met": golden_engine_reference == 1.0,
        },
        {
            "label": "Engine vs oracle agreement, seeded corpus (no target set)",
            "value": generated["engine_oracle"]["agreement_rate"],
            "unit": "rate",
        },
        {
            "label": "Engine vs oracle agreement, golden households (no target set)",
            "value": golden["engine_oracle"]["agreement_rate"],
            "unit": "rate",
        },
        {
            "label": "Engine/oracle disagreements, seeded corpus",
            "value": generated["engine_oracle"]["disagree"],
            "unit": "count",
        },
        {
            "label": "Corpus households compared with the oracle",
            "value": generated["engine_oracle"]["compared"],
            "unit": "count",
        },
        {
            "label": "Corpus households not compared (engine INCONCLUSIVE)",
            "value": generated["engine_oracle"]["not_compared_inconclusive"],
            "unit": "count",
        },
        {"label": "Disagreement classes", "value": len(classes), "unit": "count"},
        {
            "label": "Disagreements with no checked mechanism",
            "value": unexplained,
            "unit": "count",
            "target": 0,
            "met": unexplained == 0,
        },
        {
            "label": "FY2027 parameter values that differ from the oracle's",
            "value": report["parameters"]["differing"],
            "unit": "count",
        },
        {
            "label": "Oracle",
            "value": f"{report['oracle']['package']} {report['oracle']['version']}",
            "unit": "text",
        },
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=20270)
    parser.add_argument("--count", type=int, default=10_000)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    try:
        report = evaluate(args.seed, args.count)
        report["state_checks"] = state_checks()
        report["parameters"] = parameter_comparison()
        report["headline"] = headline(report)
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("policyengine"):
            print(
                f"{ORACLE_PACKAGE} is not installed: run make e2 (uv run --group oracle)",
                file=sys.stderr,
            )
            return 2
        raise
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {k: report[k] for k in ("results", "rederivation_check")}
    summary["classes"] = {k: v["rows"] for k, v in report["engine_oracle_classes"].items()}
    summary["parameters_differing"] = report["parameters"]["differing"]
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
