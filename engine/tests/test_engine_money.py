"""The named rounding rules, in integer cents."""

from __future__ import annotations

import pytest
from recount_engine.money import (
    Exact,
    round_down_to_dollar,
    round_half_up_to_dollar,
    round_up_to_dollar,
    subtract,
)


@pytest.mark.parametrize(
    ("cents", "expected"),
    [(0, 0), (101, 100), (149, 100), (150, 200), (199, 200), (35580, 35600), (89150, 89200)],
)
def test_whole_dollar_rounding_49_down_50_up(cents: int, expected: int) -> None:
    assert round_half_up_to_dollar(cents) == expected


def test_whole_dollar_rounding_of_an_exact_fraction() -> None:
    assert round_half_up_to_dollar(Exact.percent(98300, 30)) == 29500  # $294.90
    assert round_half_up_to_dollar(Exact(4999, 100)) == 0  # 49.99 cents rounds down
    assert round_half_up_to_dollar(Exact(14999, 100)) == 100  # 149.99 cents is $1.4999 -> $1
    assert round_half_up_to_dollar(Exact(5000, 100)) == 100  # exactly $0.50


def test_whole_dollar_rounding_refuses_negative_amounts() -> None:
    with pytest.raises(ValueError):
        round_half_up_to_dollar(-1)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [(Exact.percent(44800, 30), 13500), (Exact.percent(44900, 30), 13500), (Exact(0), 0),
     (Exact.percent(1000, 30), 300), (Exact(1), 100)],
)  # fmt: skip
def test_round_up_to_the_next_dollar(amount: Exact, expected: int) -> None:
    assert round_up_to_dollar(amount) == expected


def test_round_down_to_the_dollar() -> None:
    assert round_down_to_dollar(subtract(Exact(80800), Exact.percent(44800, 30))) == 67300
    assert round_down_to_dollar(Exact(-1)) == -100


def test_percent_is_exact() -> None:
    share = Exact.percent(44801, 30)
    assert (share.numerator, share.denominator) == (1344030, 100)
    assert not share.is_whole_cents()


def test_exact_rejects_a_bad_denominator() -> None:
    with pytest.raises(ValueError):
        Exact(1, 0)
