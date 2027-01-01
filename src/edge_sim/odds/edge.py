"""edge = p_model * odds_desimal - 1 (keuntungan harapan per 1 unit stake)."""

from __future__ import annotations


def edge(p_model: float, odds: float) -> float:
    if not 0.0 <= p_model <= 1.0:
        raise ValueError(f"probabilitas harus 0..1, dapat {p_model}")
    if odds <= 1.0:
        raise ValueError(f"odds desimal harus lebih dari 1, dapat {odds}")
    return p_model * odds - 1.0
