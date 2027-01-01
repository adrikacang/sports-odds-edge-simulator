"""Regresi logistik (softmax) dengan fitur pra-pertandingan: Elo, performa, selisih skor, istirahat."""

from __future__ import annotations

from collections import deque
from datetime import datetime

import numpy as np

from ..common.config import EloCfg, LogisticCfg
from ..common.schemas import Match, Sport
from .base import Prediction, ProbabilityModel
from .elo import EloRatings


class _RunningFeatures:
    """Fitur tiap laga hanya memakai laga sebelumnya, sehingga bebas kebocoran."""

    def __init__(self, sport: Sport, elo_cfg: EloCfg):
        self.sport = sport
        self.elo = EloRatings(elo_cfg)
        self.points: dict[str, deque] = {}
        self.margins: dict[str, deque] = {}

    def vector(self, home: str, away: str, when: datetime) -> list[float]:
        def average(store, team, size):
            values = list(store.get(team, ()))[-size:]
            return sum(values) / len(values) if values else 0.0

        def rest(team):
            last = self.elo.last_played.get(team)
            return 14.0 if last is None else min(14.0, (when - last).total_seconds() / 86400)

        scale = 1.0 if self.sport is Sport.SOCCER else 0.1
        return [
            (self.elo.rating(home, when) - self.elo.rating(away, when)) / 400,
            average(self.points, home, 5) - average(self.points, away, 5),
            (average(self.margins, home, 10) - average(self.margins, away, 10)) * scale,
            (rest(home) - rest(away)) / 7,
        ]

    def update(self, match: Match) -> None:
        margin = match.home_score - match.away_score
        win, draw = (3.0, 1.0) if self.sport is Sport.SOCCER else (1.0, 0.5)
        home_points = win if margin > 0 else draw if margin == 0 else 0.0
        away_points = win if margin < 0 else draw if margin == 0 else 0.0
        for team, points, diff in (
            (match.home_team, home_points, margin),
            (match.away_team, away_points, -margin),
        ):
            self.points.setdefault(team, deque(maxlen=10)).append(points)
            self.margins.setdefault(team, deque(maxlen=10)).append(diff)
        self.elo.update(match)


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


class LogisticModel(ProbabilityModel):
    name = "logistic"

    def __init__(self, sport: Sport, cfg: LogisticCfg, elo_cfg: EloCfg, history_days: int = 900):
        super().__init__(sport, history_days)
        self.cfg = cfg
        self.elo_cfg = elo_cfg
        self.classes = list(sport.selections)
        self.state = _RunningFeatures(sport, elo_cfg)
        self.weights: np.ndarray | None = None
        self.mean = np.zeros(4)
        self.scale = np.ones(4)

    def _fit(self, data: list[Match], as_of: datetime) -> None:
        self.state = _RunningFeatures(self.sport, self.elo_cfg)
        rows, labels = [], []
        for match in data:
            if match.result in self.classes:
                rows.append(self.state.vector(match.home_team, match.away_team, match.kickoff))
                labels.append(self.classes.index(match.result))
            self.state.update(match)
        if not rows:
            self.weights = None
            return
        x = np.array(rows)
        self.mean = x.mean(axis=0)
        self.scale = np.where(x.std(axis=0) > 1e-9, x.std(axis=0), 1.0)
        x = np.column_stack([(x - self.mean) / self.scale, np.ones(len(x))])
        y = np.eye(len(self.classes))[labels]
        weights = np.zeros((x.shape[1], len(self.classes)))
        penalty = np.ones_like(weights) * (self.cfg.l2 / len(x))
        penalty[-1, :] = 0.0  # intercept (keunggulan kandang) tidak dipenalti
        for _ in range(self.cfg.iterations):
            gradient = x.T @ (_softmax(x @ weights) - y) / len(x) + penalty * weights
            weights -= 0.5 * gradient
        self.weights = weights

    def predict(self, home: str, away: str, when: datetime) -> Prediction:
        if self.weights is None:
            probs = {k: 1.0 / len(self.classes) for k in self.classes}
            return self._prediction(probs, home, away)
        row = (np.array(self.state.vector(home, away, when)) - self.mean) / self.scale
        values = _softmax(np.append(row, 1.0)[None, :] @ self.weights)[0]
        return self._prediction(dict(zip(self.classes, values)), home, away)
