"""Simulasi Monte Carlo risiko modal: stake dari keyakinan model, hasil diundi dari peluang sebenarnya.

Aturan per taruhan sama dengan decision/risk.py (0.25 Kelly, batas per taruhan, eksposur harian,
stop-loss harian); hanya divektorkan agar ribuan lintasan cepat. Hasil tiap taruhan dianggap selesai
sebelum taruhan berikutnya.
"""

from __future__ import annotations

import numpy as np

from ..common.config import RiskCfg
from ..decision.kelly import stake_fraction


def simulate_paths(
    risk: RiskCfg,
    *,
    odds: float,
    p_model: float,
    wins: np.ndarray,
    bets_per_day: int,
    initial_bankroll: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """`wins` berbentuk (paths, n_bets). Return (equity (paths, n_bets+1), hari stop-loss, taruhan dipasang)."""
    paths, n_bets = wins.shape
    equity = np.empty((paths, n_bets + 1))
    equity[:, 0] = initial_bankroll
    stop_days = np.zeros(paths)
    placed = np.zeros(paths)
    fraction = stake_fraction(p_model, odds, risk.kelly_fraction, risk.max_stake_pct)
    eligible = p_model * odds - 1.0 >= risk.min_edge - 1e-12 and fraction > 0
    current = np.full(paths, float(initial_bankroll))
    for i in range(n_bets):
        if i % bets_per_day == 0:  # hari baru
            start = current.copy()
            exposure = np.zeros(paths)
            pnl = np.zeros(paths)
            counted = np.zeros(paths, dtype=bool)
        if eligible:
            stopped = pnl <= -risk.daily_stop_loss_pct * start + 1e-9
            stop_days += stopped & ~counted
            counted |= stopped
            wanted = fraction * np.maximum(0.0, np.minimum(start, current))
            room = np.maximum(0.0, risk.max_daily_exposure_pct * start - exposure)
            stake = np.minimum(np.minimum(wanted, room), np.maximum(0.0, current))
            stake = np.floor(stake / risk.stake_rounding + 1e-9) * risk.stake_rounding
            stake[(stake < risk.min_stake) | (stake <= 0) | stopped] = 0.0
            change = np.where(wins[:, i], stake * (odds - 1.0), -stake)
            exposure += stake
            pnl += change
            current = current + change
            placed += stake > 0
            # Hitung juga hari yang menyentuh stop-loss pada taruhan terakhirnya.
            hit = pnl <= -risk.daily_stop_loss_pct * start + 1e-9
            stop_days += hit & ~counted
            counted |= hit
        equity[:, i + 1] = current
    return equity, stop_days, placed


def run_risk_simulation(
    risk: RiskCfg,
    *,
    odds: float = 2.1,
    p_model: float = 0.52,
    p_true: float = 0.47,
    n_bets: int = 500,
    bets_per_day: int = 3,
    initial_bankroll: float = 10_000_000,
    paths: int = 2000,
    seed: int = 1,
) -> dict:
    rng = np.random.default_rng(seed)
    wins = rng.random((paths, n_bets)) < p_true
    equity, stop_days, placed = simulate_paths(
        risk, odds=odds, p_model=p_model, wins=wins, bets_per_day=bets_per_day, initial_bankroll=initial_bankroll
    )
    picks = np.unique(np.linspace(0, n_bets, min(101, n_bets + 1)).round().astype(int))
    quantiles = np.percentile(equity[:, picks], [5, 25, 50, 75, 95], axis=0)
    peaks = np.maximum.accumulate(equity, axis=1)
    drawdown = ((peaks - equity) / peaks).max(axis=1)
    final = equity[:, -1]
    edge_model = p_model * odds - 1.0
    return {
        "edge_model": edge_model,
        "edge_true": p_true * odds - 1.0,
        "eligible": bool(edge_model >= risk.min_edge - 1e-12),
        "stake_fraction": stake_fraction(p_model, odds, risk.kelly_fraction, risk.max_stake_pct)
        if edge_model >= risk.min_edge - 1e-12 else 0.0,
        "min_edge": risk.min_edge,
        "points": [
            {"bet": int(b), **{f"p{q}": round(float(quantiles[j, k]), 2) for j, q in enumerate((5, 25, 50, 75, 95))}}
            for k, b in enumerate(picks)
        ],
        "final": {"p5": float(np.percentile(final, 5)), "p50": float(np.median(final)),
                  "p95": float(np.percentile(final, 95)), "mean": float(final.mean())},
        "prob_loss": float((final < initial_bankroll - 1e-9).mean()),
        "max_drawdown": {"p50": float(np.median(drawdown)), "p95": float(np.percentile(drawdown, 95))},
        "prob_drawdown_over_20": float((drawdown > 0.20).mean()),
        "stop_loss_days_mean": float(stop_days.mean()),
        "bets_placed_mean": float(placed.mean()),
    }
