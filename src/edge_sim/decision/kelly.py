"""Kriteria Kelly: f = edge / (odds - 1). Dipakai seperempatnya, dengan batas per taruhan."""

from __future__ import annotations

from ..odds.edge import edge


def kelly_fraction(p_model: float, odds: float) -> float:
    value = edge(p_model, odds)
    return 0.0 if value <= 0 else value / (odds - 1.0)


def stake_fraction(p_model: float, odds: float, multiplier: float = 0.25, max_pct: float = 0.02) -> float:
    return min(multiplier * kelly_fraction(p_model, odds), max_pct)
