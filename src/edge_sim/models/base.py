"""Antarmuka model probabilitas. fit() hanya boleh melihat pertandingan sebelum `as_of`."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from ..common.config import ModelCfg
from ..common.schemas import Match, Sport


@dataclass(frozen=True)
class Prediction:
    probs: dict[str, float]
    home_matches: int
    away_matches: int


def training_window(matches: Iterable[Match], as_of: datetime, history_days: int) -> list[Match]:
    start = as_of - timedelta(days=history_days)
    usable = [m for m in matches if m.finished and start <= m.kickoff < as_of]
    return sorted(usable, key=lambda m: (m.kickoff, m.match_id))


class ProbabilityModel(ABC):
    name = "base"

    def __init__(self, sport: Sport, history_days: int = 900):
        self.sport = sport
        self.history_days = history_days
        self.as_of: datetime | None = None
        self.train_size = 0
        self._counts: Counter[str] = Counter()

    def fit(self, matches: Iterable[Match], as_of: datetime) -> "ProbabilityModel":
        data = training_window(matches, as_of, self.history_days)
        self.as_of = as_of
        self.train_size = len(data)
        self._counts = Counter()
        for m in data:
            self._counts[m.home_team] += 1
            self._counts[m.away_team] += 1
        self._fit(data, as_of)
        return self

    def team_matches(self, team: str) -> int:
        return self._counts.get(team, 0)

    def _prediction(self, probs: dict[str, float], home: str, away: str) -> Prediction:
        total = sum(probs.values())
        clean = {k: float(v / total) for k, v in probs.items()}
        return Prediction(clean, self.team_matches(home), self.team_matches(away))

    @abstractmethod
    def _fit(self, data: list[Match], as_of: datetime) -> None: ...

    @abstractmethod
    def predict(self, home: str, away: str, when: datetime) -> Prediction: ...


def model_confidence(prediction: Prediction, sport: Sport, cfg: ModelCfg) -> float:
    """Confidence berbasis kecukupan data: 1.0 jika kedua tim punya cukup riwayat."""
    full = getattr(cfg.full_confidence_matches, sport.value)
    return min(1.0, min(prediction.home_matches, prediction.away_matches) / full)
