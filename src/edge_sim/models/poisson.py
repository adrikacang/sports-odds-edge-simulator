"""Model Poisson (serangan x pertahanan x kandang) dengan bobot waktu dan koreksi Dixon-Coles."""

from __future__ import annotations

import math
from datetime import datetime

import numpy as np

from ..common.config import PoissonCfg
from ..common.schemas import Match, Sport
from .base import Prediction, ProbabilityModel


def score_matrix(lambda_home: float, lambda_away: float, rho: float = 0.0, max_goals: int = 10) -> np.ndarray:
    """matrix[i, j] = P(tuan rumah mencetak i gol, tamu mencetak j gol)."""
    goals = np.arange(max_goals + 1)
    factorials = np.array([math.factorial(int(g)) for g in goals], dtype=float)
    home = np.exp(-lambda_home) * np.power(lambda_home, goals) / factorials
    away = np.exp(-lambda_away) * np.power(lambda_away, goals) / factorials
    matrix = np.outer(home, away)
    if rho:
        matrix[0, 0] *= 1 - lambda_home * lambda_away * rho
        matrix[0, 1] *= 1 + lambda_home * rho
        matrix[1, 0] *= 1 + lambda_away * rho
        matrix[1, 1] *= 1 - rho
        matrix = np.clip(matrix, 0.0, None)
    return matrix / matrix.sum()


def outcome_probabilities(matrix: np.ndarray) -> dict[str, float]:
    return {
        "home": float(np.tril(matrix, -1).sum()),
        "draw": float(np.trace(matrix)),
        "away": float(np.triu(matrix, 1).sum()),
    }


class PoissonModel(ProbabilityModel):
    name = "poisson"

    def __init__(self, sport: Sport, cfg: PoissonCfg, history_days: int = 900):
        if sport is not Sport.SOCCER:
            raise ValueError("model Poisson hanya untuk sepak bola")
        super().__init__(sport, history_days)
        self.cfg = cfg
        self._index: dict[str, int] = {}
        self._attack = np.ones(0)
        self._defence = np.ones(0)
        self.base_home, self.base_away, self.rho = 1.4, 1.1, 0.0

    def _fit(self, data: list[Match], as_of: datetime) -> None:
        if not data:
            self._index, self._attack, self._defence = {}, np.ones(0), np.ones(0)
            self.base_home, self.base_away, self.rho = 1.4, 1.1, 0.0
            return
        teams = sorted({m.home_team for m in data} | {m.away_team for m in data})
        self._index = {team: i for i, team in enumerate(teams)}
        n = len(teams)
        h = np.array([self._index[m.home_team] for m in data])
        a = np.array([self._index[m.away_team] for m in data])
        hg = np.array([m.home_score for m in data], dtype=float)
        ag = np.array([m.away_score for m in data], dtype=float)
        age = np.array([(as_of - m.kickoff).total_seconds() / 86400 for m in data])
        w = np.power(0.5, age / self.cfg.half_life_days)

        base_home = max(float((w * hg).sum() / w.sum()), 0.1)
        base_away = max(float((w * ag).sum() / w.sum()), 0.1)
        prior = max(self.cfg.prior_matches * (base_home + base_away) / 2, 1e-6)
        scored = np.bincount(h, w * hg, n) + np.bincount(a, w * ag, n)
        conceded = np.bincount(h, w * ag, n) + np.bincount(a, w * hg, n)
        attack, defence = np.ones(n), np.ones(n)
        for _ in range(200):
            expected_for = np.bincount(h, w * base_home * defence[a], n) + np.bincount(
                a, w * base_away * defence[h], n
            )
            new_attack = (scored + prior) / (expected_for + prior)
            expected_against = np.bincount(h, w * base_away * new_attack[a], n) + np.bincount(
                a, w * base_home * new_attack[h], n
            )
            new_defence = (conceded + prior) / (expected_against + prior)
            new_attack /= new_attack.mean()
            new_defence /= new_defence.mean()
            base_home = max(float((w * hg).sum() / (w * new_attack[h] * new_defence[a]).sum()), 0.1)
            base_away = max(float((w * ag).sum() / (w * new_attack[a] * new_defence[h]).sum()), 0.1)
            change = max(np.abs(new_attack - attack).max(), np.abs(new_defence - defence).max())
            attack, defence = new_attack, new_defence
            if change < 1e-8:
                break
        self._attack, self._defence = attack, defence
        self.base_home, self.base_away = base_home, base_away
        self.rho = 0.0
        if self.cfg.dixon_coles:
            self.rho = self._fit_rho(
                base_home * attack[h] * defence[a], base_away * attack[a] * defence[h], hg, ag, w
            )

    @staticmethod
    def _fit_rho(lh, la, hg, ag, w) -> float:
        """Cari rho Dixon-Coles dengan likelihood berbobot pada skor rendah (0-0, 1-0, 0-1, 1-1)."""
        low = (hg <= 1) & (ag <= 1)
        if low.sum() < 20:
            return 0.0
        x, y, lh, la, w = hg[low], ag[low], lh[low], la[low], w[low]
        grid = np.linspace(-0.2, 0.2, 81)
        g = grid[:, None]
        tau = np.ones((grid.size, x.size))
        m00, m01, m10, m11 = (x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1)
        tau[:, m00] = 1 - lh[m00] * la[m00] * g
        tau[:, m01] = 1 + lh[m01] * g
        tau[:, m10] = 1 + la[m10] * g
        tau[:, m11] = 1 - g
        valid = (tau > 0).all(axis=1)
        likelihood = np.where(valid, (w * np.log(np.clip(tau, 1e-12, None))).sum(axis=1), -np.inf)
        return float(grid[int(np.argmax(likelihood))])

    def expected_goals(self, home: str, away: str) -> tuple[float, float]:
        """Tim tak dikenal dianggap rata-rata (confidence-nya 0, jadi tidak akan dipertaruhkan)."""
        i, j = self._index.get(home), self._index.get(away)
        attack_home = self._attack[i] if i is not None else 1.0
        defence_home = self._defence[i] if i is not None else 1.0
        attack_away = self._attack[j] if j is not None else 1.0
        defence_away = self._defence[j] if j is not None else 1.0
        return (
            float(self.base_home * attack_home * defence_away),
            float(self.base_away * attack_away * defence_home),
        )

    def predict(self, home: str, away: str, when: datetime) -> Prediction:
        lambda_home, lambda_away = self.expected_goals(home, away)
        matrix = score_matrix(lambda_home, lambda_away, self.rho, self.cfg.max_goals)
        return self._prediction(outcome_probabilities(matrix), home, away)
