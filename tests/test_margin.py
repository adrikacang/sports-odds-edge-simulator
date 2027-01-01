import pytest

from edge_sim.odds.margin import (
    overround,
    remove_margin,
    remove_margin_proportional,
    remove_margin_shin,
    shin,
)


def test_overround():
    assert overround([1.9, 1.9]) == pytest.approx(2 / 1.9 - 1)


def test_proportional_sums_to_one_and_keeps_ratios():
    p = remove_margin_proportional([2.0, 3.5, 3.8])
    assert sum(p) == pytest.approx(1)
    assert p[0] / p[1] == pytest.approx(3.5 / 2.0)


@pytest.mark.parametrize("method", ["proportional", "shin"])
def test_symmetric_two_way_market_is_half_half(method):
    assert remove_margin([1.9, 1.9], method) == pytest.approx([0.5, 0.5])


def test_shin_two_way_equals_additive_method():
    odds = [1.25, 4.0]
    half = overround(odds) / 2
    assert remove_margin_shin(odds) == pytest.approx([1 / 1.25 - half, 1 / 4.0 - half], abs=1e-9)


def test_shin_removes_more_margin_from_longshots():
    odds = [1.30, 5.5, 11.0]
    z, probs = shin(odds)
    assert 0 < z < 1
    assert sum(probs) == pytest.approx(1)
    proportional = remove_margin_proportional(odds)
    assert probs[2] < proportional[2]
    assert probs[0] > proportional[0]


def test_market_without_margin_is_unchanged():
    assert remove_margin_shin([2.0, 2.0]) == pytest.approx([0.5, 0.5])
    assert remove_margin_shin([4.0, 4.0, 2.0]) == pytest.approx([0.25, 0.25, 0.5])


@pytest.mark.parametrize("bad", [[1.0, 2.0], [0.5, 2.0], [float("nan"), 2.0], [float("inf"), 2.0], [2.0]])
def test_invalid_odds_rejected(bad):
    with pytest.raises(ValueError):
        remove_margin(bad)


def test_unknown_method_rejected():
    with pytest.raises(ValueError):
        remove_margin([2.0, 2.0], "lain")
