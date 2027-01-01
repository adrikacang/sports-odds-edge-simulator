import pytest

from edge_sim.decision.kelly import kelly_fraction, stake_fraction


def test_full_kelly_is_edge_over_net_odds():
    assert kelly_fraction(0.56, 1.90) == pytest.approx(0.064 / 0.9)


def test_no_edge_means_no_stake():
    assert kelly_fraction(0.50, 1.90) == 0
    assert stake_fraction(0.50, 1.90, 0.25, 0.02) == 0


def test_quarter_kelly_below_cap():
    assert stake_fraction(0.56, 1.90, 0.25, 0.02) == pytest.approx(0.25 * 0.064 / 0.9)


def test_stake_fraction_capped_at_two_percent():
    assert stake_fraction(0.80, 2.0, 0.25, 0.02) == pytest.approx(0.02)
