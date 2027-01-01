"""Metrik evaluasi: CLV, ROI, hit rate, max drawdown, Brier, log loss, kalibrasi."""

from __future__ import annotations

import math
from collections import Counter
from typing import Sequence

import numpy as np

from ..backtest.engine import BacktestResult

MIN_SAMPLE = 200


def max_drawdown(equity: Sequence[float]) -> float:
    """Penurunan terdalam dari puncak sebelumnya, sebagai pecahan."""
    peak, worst = -math.inf, 0.0
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, (peak - value) / peak)
    return worst


def brier(probs: Sequence[dict[str, float]], outcomes: Sequence[str]) -> float | None:
    """Brier multikelas: 0 sempurna, 2 terburuk."""
    if not probs:
        return None
    return float(np.mean([sum((p[k] - (k == o)) ** 2 for k in p) for p, o in zip(probs, outcomes)]))


def log_loss(probs: Sequence[dict[str, float]], outcomes: Sequence[str]) -> float | None:
    if not probs:
        return None
    return float(np.mean([-math.log(max(p[o], 1e-12)) for p, o in zip(probs, outcomes)]))


def calibration(probs: Sequence[dict[str, float]], outcomes: Sequence[str], bins: int = 10) -> list[dict]:
    pairs = [(p[k], 1.0 if k == o else 0.0) for p, o in zip(probs, outcomes) for k in p]
    table = []
    for i in range(bins):
        low, high = i / bins, (i + 1) / bins
        members = [(p, y) for p, y in pairs if low <= p < high or (i == bins - 1 and p == 1.0)]
        if members:
            table.append({
                "p_mean": float(np.mean([p for p, _ in members])),
                "observed": float(np.mean([y for _, y in members])),
                "n": len(members),
            })
    return table


def bootstrap_roi(stakes: Sequence[float], pnls: Sequence[float], samples: int = 2000, seed: int = 0):
    """Interval 95% untuk ROI dengan resampling taruhan."""
    if len(stakes) < 2:
        return None, None
    rng = np.random.default_rng(seed)
    stakes, pnls = np.asarray(stakes, float), np.asarray(pnls, float)
    index = rng.integers(0, len(stakes), size=(samples, len(stakes)))
    rois = pnls[index].sum(axis=1) / stakes[index].sum(axis=1)
    low, high = np.percentile(rois, [2.5, 97.5])
    return float(low), float(high)


def _mean(values: list[float]) -> float | None:
    return float(np.mean(values)) if values else None


def verdict(summary: dict) -> dict:
    n = summary["n_bets"]
    clv = summary.get("clv_fair_mean")
    low = summary.get("roi_ci_low")
    # Bandingkan hanya pada laga yang sama (yang punya closing).
    model, closing = summary.get("brier_model_vs_closing"), summary.get("brier_closing")
    worse = model is not None and closing is not None and model > closing
    calibration_note = (
        " Peluang model juga masih kalah akurat dari closing line (Brier lebih tinggi)." if worse else ""
    )
    closing_only = summary.get("closing_only")
    if closing_only:
        calibration_note += (" CLV tidak bisa diukur: data hanya punya satu harga per laga, "
                             "jadi keputusan memakai harga penutupan.")
    if n == 0:
        return {"level": "warning", "title": "Tidak ada taruhan yang lolos filter",
                "detail": "Edge atau confidence tidak pernah mencapai batas minimum." + calibration_note}
    if n < MIN_SAMPLE:
        return {"level": "warning", "title": "Sampel terlalu kecil untuk disimpulkan",
                "detail": f"Baru {n} taruhan; butuh setidaknya {MIN_SAMPLE}, idealnya ribuan." + calibration_note}
    if closing_only:
        if low is not None and low > 0:
            return {"level": "warning", "title": "ROI positif, tetapi CLV tidak bisa diukur",
                    "detail": "Konfirmasi dengan data yang punya odds sebelum penutupan." + calibration_note}
        return {"level": "bad", "title": "Belum ada bukti edge",
                "detail": "Interval 95% ROI mencakup nol atau negatif." + calibration_note}
    if clv is not None and clv <= 0:
        return {"level": "bad", "title": "Belum ada bukti edge",
                "detail": "CLV terhadap peluang closing nol atau negatif: odds yang diambil tidak lebih baik "
                          "dari harga penutupan. ROI positif dalam kondisi ini kemungkinan keberuntungan."
                          + calibration_note}
    if low is not None and low > 0 and clv is not None and clv > 0:
        return {"level": "good", "title": "Ada indikasi edge pada data ini",
                "detail": "CLV positif dan batas bawah interval ROI di atas nol. Konfirmasi dengan paper trading "
                          "ke depan sebelum mempercayainya." + calibration_note}
    return {"level": "warning", "title": "Indikasi lemah",
            "detail": "Interval 95% ROI masih mencakup nol, jadi hasil belum bisa dibedakan dari keberuntungan."
                      + calibration_note}


def summarize(result: BacktestResult) -> dict:
    bets = result.bets
    predictions = result.predictions
    staked = sum(b.decision.stake for b in bets)
    profit = sum(b.pnl for b in bets)
    wins = sum(b.won for b in bets)
    low, high = bootstrap_roi([b.decision.stake for b in bets], [b.pnl for b in bets])
    outcomes = [p.outcome for p in predictions]
    with_closing = [p for p in predictions if p.closing]
    closing_outcomes = [p.outcome for p in with_closing]
    skipped = Counter(d.reason_code for d in result.decisions if d.action == "skip")
    closing_only = bool(result.params.get("closing_only"))
    clvs = [] if closing_only else [b for b in bets if b.clv is not None]
    summary = {
        "n_matches": len(predictions),
        "n_bets": len(bets),
        "wins": wins,
        "hit_rate": wins / len(bets) if bets else None,
        "total_staked": staked,
        "profit": profit,
        "roi": profit / staked if staked else None,
        "roi_ci_low": low,
        "roi_ci_high": high,
        "initial_bankroll": result.initial_bankroll,
        "final_bankroll": result.final_bankroll,
        "growth": result.final_bankroll / result.initial_bankroll - 1,
        "max_drawdown": max_drawdown([value for _, value in result.equity]),
        "avg_odds": _mean([b.decision.odds for b in bets]),
        "avg_edge": _mean([b.decision.edge for b in bets]),
        "closing_only": closing_only,
        "clv_mean": _mean([b.clv for b in clvs]),
        "clv_fair_mean": _mean([b.clv_fair for b in clvs if b.clv_fair is not None]),
        "clv_beat_rate": _mean([1.0 if b.clv > 0 else 0.0 for b in clvs]),
        "brier_model": brier([p.model for p in predictions], outcomes),
        "brier_model_no_news": brier([p.base for p in predictions], outcomes),
        "brier_market": brier([p.market for p in predictions], outcomes),
        "brier_closing": brier([p.closing for p in with_closing], closing_outcomes),
        "brier_model_vs_closing": brier([p.model for p in with_closing], closing_outcomes),
        "log_loss_model": log_loss([p.model for p in predictions], outcomes),
        "log_loss_closing": log_loss([p.closing for p in with_closing], closing_outcomes),
        "skipped": {k: skipped.get(k, 0) for k in ("edge", "confidence", "stop_loss", "exposure", "odds", "stake", "cash")},
    }
    summary["verdict"] = verdict(summary)
    return summary


def calibration_series(result: BacktestResult) -> dict:
    outcomes = [p.outcome for p in result.predictions]
    with_closing = [p for p in result.predictions if p.closing]
    return {
        "model": calibration([p.model for p in result.predictions], outcomes),
        "closing": calibration([p.closing for p in with_closing], [p.outcome for p in with_closing]),
    }


def by_league(result: BacktestResult) -> list[dict]:
    rows = []
    for league in sorted({p.league for p in result.predictions}):
        bets = [b for b in result.bets if b.decision.league == league]
        staked = sum(b.decision.stake for b in bets)
        profit = sum(b.pnl for b in bets)
        rows.append({
            "league": league,
            "n_bets": len(bets),
            "profit": profit,
            "roi": profit / staked if staked else None,
            "clv_mean": None if result.params.get("closing_only")
            else _mean([b.clv for b in bets if b.clv is not None]),
        })
    return rows


def bet_rows(result: BacktestResult) -> list[dict]:
    rows = []
    for b in result.bets:
        d = b.decision
        rows.append({
            "kickoff": d.kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "league": d.league, "home": d.home_team, "away": d.away_team, "selection": d.selection,
            "odds": d.odds, "closing_odds": b.closing_odds,
            "clv": None if result.params.get("closing_only") else b.clv,
            "p_model": d.p_model, "p_market": d.p_market, "edge": d.edge, "stake": d.stake,
            "score": f"{b.home_score}-{b.away_score}", "result": "won" if b.won else "lost",
            "pnl": round(b.pnl, 2), "bankroll_after": round(b.bankroll_after, 2),
        })
    return rows
