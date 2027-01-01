"""Menghapus margin bandar dari odds desimal (metode proporsional dan Shin)."""

from __future__ import annotations

import math
from typing import Sequence


def _validate(odds: Sequence[float]) -> None:
    if len(odds) < 2:
        raise ValueError("butuh minimal dua odds")
    for value in odds:
        if not math.isfinite(value) or value <= 1.0:
            raise ValueError(f"odds desimal harus lebih dari 1, dapat {value}")


def implied_probabilities(odds: Sequence[float]) -> list[float]:
    _validate(odds)
    return [1.0 / value for value in odds]


def overround(odds: Sequence[float]) -> float:
    """Margin bandar: jumlah implied probability dikurangi 1."""
    return sum(implied_probabilities(odds)) - 1.0


def plausible(odds: Sequence[float]) -> bool:
    """Total peluang tersirat satu pasar lengkap harus 95-130%; di luar itu angkanya hampir pasti salah baca."""
    return 0.95 <= sum(implied_probabilities(odds)) <= 1.30


def remove_margin_proportional(odds: Sequence[float]) -> list[float]:
    implied = implied_probabilities(odds)
    total = sum(implied)
    return [p / total for p in implied]


def shin(odds: Sequence[float], tol: float = 1e-13, max_iter: int = 200) -> tuple[float, list[float]]:
    """Metode Shin. Mengembalikan (z, probabilitas), z = perkiraan porsi petaruh berinformasi."""
    implied = implied_probabilities(odds)
    booksum = sum(implied)
    if booksum <= 1.0:  # tanpa margin (atau arbitrase): tidak ada yang bisa dimodelkan
        return 0.0, remove_margin_proportional(odds)

    def probabilities(z: float) -> list[float]:
        return [(math.sqrt(z * z + 4 * (1 - z) * p * p / booksum) - z) / (2 * (1 - z)) for p in implied]

    low, high = 0.0, 1.0 - 1e-9
    for _ in range(max_iter):
        mid = (low + high) / 2
        if sum(probabilities(mid)) > 1.0:
            low = mid
        else:
            high = mid
        if high - low < tol:
            break
    z = (low + high) / 2
    result = probabilities(z)
    total = sum(result)
    return z, [p / total for p in result]


def remove_margin_shin(odds: Sequence[float]) -> list[float]:
    return shin(odds)[1]


def remove_margin(odds: Sequence[float], method: str = "shin") -> list[float]:
    if method == "shin":
        return remove_margin_shin(odds)
    if method == "proportional":
        return remove_margin_proportional(odds)
    raise ValueError(f"metode margin tidak dikenal: {method}")


def fair_probabilities(prices: dict[str, float], method: str = "shin") -> dict[str, float]:
    """prices: {"home": 1.9, "draw": 3.5, "away": 4.2} -> probabilitas wajar per pilihan."""
    keys = list(prices)
    values = remove_margin([prices[k] for k in keys], method)
    return dict(zip(keys, values))
