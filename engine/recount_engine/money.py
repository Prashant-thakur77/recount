"""Integer-cent arithmetic and the named rounding rules.

A percentage of an amount is kept as an exact fraction (numerator, denominator) of cents until
a named rule rounds it. No float is ever created.
"""

from __future__ import annotations

from dataclasses import dataclass

Cents = int


@dataclass(frozen=True)
class Exact:
    """An exact amount of cents: numerator / denominator, denominator > 0."""

    numerator: int
    denominator: int = 1

    def __post_init__(self) -> None:
        if self.denominator <= 0:
            raise ValueError("denominator must be positive")

    @classmethod
    def percent(cls, cents: Cents, percent: int) -> Exact:
        """`percent`% of `cents`, exactly (20% of 177_900 is 35_580; 30% of 44_801 is 13_440.3)."""
        return cls(cents * percent, 100)

    def is_whole_cents(self) -> bool:
        return self.numerator % self.denominator == 0


def round_half_up_to_dollar(amount: Exact | Cents) -> Cents:
    """RULE ROUND.INCOME_WHOLE_DOLLAR, 7 CFR 273.10(e)(1)(ii)(A).

    "Round down each income and allotment calculation that ends in 1 through 49 cents and round
    up each calculation that ends in 50 through 99 cents."
    """
    exact = amount if isinstance(amount, Exact) else Exact(amount)
    if exact.numerator < 0:
        raise ValueError("whole-dollar rounding applies to non-negative amounts")
    n, d = exact.numerator, exact.denominator
    return ((n + 50 * d) // (100 * d)) * 100


def round_up_to_dollar(amount: Exact | Cents) -> Cents:
    """RULE ROUND.NET_30PCT_UP, 7 CFR 273.10(e)(2)(ii)(A)(1).

    "The State agency shall round the 30 percent of net income up to the nearest higher dollar."
    """
    exact = amount if isinstance(amount, Exact) else Exact(amount)
    n, d = exact.numerator, exact.denominator
    return -((-n) // (100 * d)) * 100


def round_down_to_dollar(amount: Exact | Cents) -> Cents:
    """RULE ROUND.ALLOTMENT_DOWN, 7 CFR 273.10(e)(2)(ii)(A)(2).

    "... after subtracting the 30 percent of net income from the appropriate Thrifty Food Plan,
    the State agency shall round the allotment down to the nearest lower dollar."
    """
    exact = amount if isinstance(amount, Exact) else Exact(amount)
    n, d = exact.numerator, exact.denominator
    return (n // (100 * d)) * 100


def subtract(a: Exact, b: Exact) -> Exact:
    return Exact(
        a.numerator * b.denominator - b.numerator * a.denominator, a.denominator * b.denominator
    )
