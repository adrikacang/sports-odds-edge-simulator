"""Rating Elo. Basket: 2 hasil. Sepak bola: skor harapan dipecah menjadi menang/seri/kalah."""

from __future__ import annotations

import math
from datetime import datetime

from ..common.config import EloCfg
from ..common.schemas import Match, Sport
from .base import Prediction, ProbabilityModel

START_RATING = 1500.0


def expected_score(rating_diff: float) -> float:
    return 1.0 / (1.0 + 10 ** (-rating_diff / 400.0))


class EloRatings:
    """Rating berjalan; dipakai juga sebagai fitur model logistik."""

    def __init__(self, cfg: EloCfg):
        self.cfg = cfg
        self.ratings: dict[str, float] = {}
        self.last_played: dict[str, datetime] = {}

    def rating(self, team: str, when: datetime) -> float:
        value = self.ratings.get(team, START_RATING)
        last = self.last_played.get(team)
        if last is not None and (when - last).days > self.cfg.offseason_days:
            value = START_RATING + (value - START_RATING) * (1 - self.cfg.season_regression)
        return value

    def update(self, match: Match) -> float:
        """Perbarui rating dan kembalikan skor harapan tuan rumah sebelum pertandingan."""
        home = self.rating(match.home_team, match.kickoff)
        away = self.rating(match.away_team, match.kickoff)
        diff = home + self.cfg.home_advantage - away
        expected = expected_score(diff)
        margin = match.home_score - match.away_score
        actual = 1.0 if margin > 0 else 0.0 if margin < 0 else 0.5
        k = self.cfg.k
        if self.cfg.use_margin and margin != 0:
            winner_diff = diff if margin > 0 else -diff
            k *= math.log(abs(margin) + 1) * 2.2 / max(0.2, winner_diff * 0.001 + 2.2)
        delta = k * (actual - expected)
        self.ratings[match.home_team] = home + delta
        self.ratings[match.away_team] = away - delta
        self.last_played[match.home_team] = match.kickoff
        self.last_played[match.away_team] = match.kickoff
        return expected


def three_way(expected: float, draw_base: float) -> dict[str, float]:
    """P(seri) memuncak saat laga seimbang; menang + setengah seri tetap sama dengan skor harapan."""
    draw = draw_base * 4 * expected * (1 - expected)
    return {"home": max(1e-6, expected - draw / 2), "draw": draw, "away": max(1e-6, 1 - expected - draw / 2)}


class EloModel(ProbabilityModel):
    name = "elo"

    def __init__(self, sport: Sport, cfg: EloCfg, history_days: int = 900):
        super().__init__(sport, history_days)
        self.cfg = cfg
        self.state = EloRatings(cfg)
        self.draw_base = 0.26

    def _fit(self, data: list[Match], as_of: datetime) -> None:
        self.state = EloRatings(self.cfg)
        draws = weight = 0.0
        for match in data:
            expected = self.state.update(match)
            weight += 4 * expected * (1 - expected)
            draws += 1.0 if match.home_score == match.away_score else 0.0
        if self.sport is Sport.SOCCER and weight > 0:
            self.draw_base = min(0.45, max(0.05, draws / weight))

    def predict(self, home: str, away: str, when: datetime) -> Prediction:
        diff = self.state.rating(home, when) + self.cfg.home_advantage - self.state.rating(away, when)
        expected = expected_score(diff)
        if self.sport is Sport.SOCCER:
            probs = three_way(expected, self.draw_base)
        else:
            probs = {"home": expected, "away": 1 - expected}
        return self._prediction(probs, home, away)
