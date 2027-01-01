import pytest

from edge_sim.odds.edge import edge


def test_edge_formula():
    assert edge(0.56, 1.90) == pytest.approx(0.064)
    assert edge(0.52, 1.90) == pytest.approx(-0.012)


def test_fair_odds_have_zero_edge():
    assert edge(0.25, 4.0) == pytest.approx(0.0)


@pytest.mark.parametrize("p, odds", [(-0.1, 2.0), (1.1, 2.0), (0.5, 1.0)])
def test_invalid_input_rejected(p, odds):
    with pytest.raises(ValueError):
        edge(p, odds)
