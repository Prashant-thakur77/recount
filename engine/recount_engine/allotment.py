"""The benefit: 7 CFR 273.10(e)(2)(ii) and (iii). The benefit lines always sum to the allotment."""

from __future__ import annotations

from recount_engine.explain import Explanation
from recount_engine.household import Household, Options
from recount_engine.money import (
    Cents,
    Exact,
    round_down_to_dollar,
    round_up_to_dollar,
    subtract,
)
from recount_engine.params import Params, regulatory


def allotment(
    household: Household,
    options: Options,
    params: Params,
    net: Cents,
    explanation: Explanation,
) -> Cents:
    size, area = household.unit_size, household.area
    maximum = params.max_allotment(area, size)
    explanation.add("SNAP.MAX_ALLOTMENT", maximum.cents, param=maximum.path)

    share = Exact.percent(net, regulatory().net_income_contribution_percent)
    if options.net_30pct_rounding == "round_30pct_up":
        contribution = round_up_to_dollar(share)
        amount = maximum.cents - contribution
        explanation.add(
            "SNAP.NET_30PCT",
            -contribution,
            rounding="ROUND.NET_30PCT_UP",
            param="regulatory.net_income_contribution_percent",
        )
    else:
        amount = round_down_to_dollar(subtract(Exact(maximum.cents), share))
        explanation.add(
            "SNAP.NET_30PCT",
            amount - maximum.cents,
            rounding="ROUND.ALLOTMENT_DOWN",
            param="regulatory.net_income_contribution_percent",
            note="30% of net income is not rounded; the allotment is rounded down",
        )

    if amount < 0:
        explanation.add("SNAP.ALLOTMENT_FLOOR", -amount)
        amount = 0

    minimum, max_unit_size = params.minimum_benefit(area)
    if size <= max_unit_size and amount < minimum.cents:
        explanation.add("SNAP.MINIMUM_BENEFIT", minimum.cents - amount, param=minimum.path)
        amount = minimum.cents
    return amount
