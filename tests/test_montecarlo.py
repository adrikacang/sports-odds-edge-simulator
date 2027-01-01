from datetime import date

import numpy as np
import pytest

from edge_sim.common.config import RiskCfg
from edge_sim.decision.risk import DayState, size_stake
from edge_sim.evaluation.montecarlo import run_risk_simulation, simulate_paths

RISK = RiskCfg(min_stake=10_000)
BANK = 10_000_000


def scalar_path(odds, p_model, wins, bets_per_day, initial):
    """Referensi: aturan mesin keputusan yang sebenarnya, satu lintasan."""
    equity, values, day = initial, [initial], None
    for i, won in enumerate(wins):
        if i % bets_per_day == 0:
            day = DayState(date(2027, 1, 1), equity)
        stake, code = size_stake(p_model, odds, RISK, day, equity, equity)
        if code == "ok" and p_model * odds - 1 >= RISK.min_edge:
            change = stake * (odds - 1) if won else -stake
            day.exposure += stake
            day.realized_pnl += change
            equity += change
        values.append(equity)
    return values


@pytest.mark.parametrize("odds,p_model,bets_per_day", [(2.1, 0.55, 3), (4.0, 0.30, 6), (1.5, 0.75, 10)])
def test_vectorised_rules_match_decision_engine(odds, p_model, bets_per_day):
    rng = np.random.default_rng(3)
    wins = rng.random((4, 300)) < p_model - 0.1  # banyak kalah agar stop-loss tersentuh
    equity, _, _ = simulate_paths(RISK, odds=odds, p_model=p_model, wins=wins,
                                  bets_per_day=bets_per_day, initial_bankroll=BANK)
    for row, path in zip(wins, equity):
        assert path == pytest.approx(scalar_path(odds, p_model, row, bets_per_day, BANK))


def test_no_bets_below_min_edge():
    result = run_risk_simulation(RISK, initial_bankroll=BANK, odds=2.0, p_model=0.51, p_true=0.6, n_bets=50, paths=100)
    assert not result["eligible"] and result["stake_fraction"] == 0
    assert result["bets_placed_mean"] == 0 and result["prob_loss"] == 0
    assert result["final"]["p50"] == BANK


def test_no_bets_above_max_edge():
    capped = RISK.model_copy(update={"max_edge": 0.20})
    common = dict(initial_bankroll=BANK, odds=2.0, p_true=0.6, n_bets=50, paths=100)
    assert run_risk_simulation(capped, p_model=0.59, **common)["eligible"]
    result = run_risk_simulation(capped, p_model=0.65, **common)
    assert not result["eligible"] and result["bets_placed_mean"] == 0


def test_overconfident_model_loses_and_true_edge_wins():
    common = dict(initial_bankroll=BANK, odds=2.1, p_model=0.55, n_bets=1000, paths=500, seed=5)
    bad = run_risk_simulation(RISK, p_true=0.45, **common)
    good = run_risk_simulation(RISK, p_true=0.55, **common)
    assert bad["final"]["p50"] < BANK < good["final"]["p50"]
    assert bad["prob_loss"] > 0.9 > good["prob_loss"]
    assert good["stake_fraction"] <= RISK.max_stake_pct


def test_seed_is_deterministic_and_points_bounded():
    a = run_risk_simulation(RISK, initial_bankroll=BANK, n_bets=5000, paths=100, seed=9)
    b = run_risk_simulation(RISK, initial_bankroll=BANK, n_bets=5000, paths=100, seed=9)
    assert a == b
    assert len(a["points"]) == 101 and a["points"][0]["bet"] == 0 and a["points"][-1]["bet"] == 5000
    assert all(p["p5"] <= p["p50"] <= p["p95"] for p in a["points"])
