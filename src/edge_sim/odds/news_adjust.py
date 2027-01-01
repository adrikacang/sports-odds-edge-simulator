"""Menggeser probabilitas model berdasarkan sinyal berita, dibatasi keras +/- max_shift."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from ..common.config import NewsAdjustCfg
from ..common.schemas import Match, NewsSignal
from ..common.teams import same_team

_FLOOR = 0.001


def latest_signal(signals: Iterable[NewsSignal], team: str, before: datetime | None) -> NewsSignal | None:
    """Sinyal terbaru untuk tim. Dengan `before`, sinyal tanpa waktu atau sesudahnya diabaikan."""
    usable = []
    for signal in signals:
        if not same_team(signal.team, team):
            continue
        if before is not None and (signal.as_of is None or signal.as_of > before):
            continue
        usable.append(signal)
    if not usable:
        return None
    return max(usable, key=lambda s: s.as_of.timestamp() if s.as_of else 0.0)


def news_shift(home: NewsSignal | None, away: NewsSignal | None, cfg: NewsAdjustCfg) -> float:
    """Pergeseran peluang ke arah tuan rumah, dalam satuan probabilitas."""
    home_score = home.impact * home.confidence if home else 0.0
    away_score = away.impact * away.confidence if away else 0.0
    raw = cfg.points_per_impact * (home_score - away_score)
    return max(-cfg.max_shift, min(cfg.max_shift, raw))


def apply_shift(probs: dict[str, float], shift: float) -> dict[str, float]:
    """Pindahkan massa antara home dan away (draw tetap), sehingga jumlah tetap 1."""
    if shift >= 0:
        moved = max(0.0, min(shift, probs["away"] - _FLOOR))
    else:
        moved = -max(0.0, min(-shift, probs["home"] - _FLOOR))
    adjusted = dict(probs)
    adjusted["home"] = probs["home"] + moved
    adjusted["away"] = probs["away"] - moved
    return adjusted


def adjust_for_news(
    probs: dict[str, float],
    match: Match,
    signals: Iterable[NewsSignal],
    before: datetime | None,
    cfg: NewsAdjustCfg,
) -> tuple[dict[str, float], float, list[NewsSignal]]:
    signals = list(signals)
    home = latest_signal(signals, match.home_team, before)
    away = latest_signal(signals, match.away_team, before)
    shift = news_shift(home, away, cfg)
    adjusted = apply_shift(probs, shift)
    applied = adjusted["home"] - probs["home"]
    return adjusted, applied, [s for s in (home, away) if s is not None]
