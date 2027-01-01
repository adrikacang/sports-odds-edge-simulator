"""Poisson lintas liga untuk kompetisi Eropa (Liga Champions).

Laga domestik hanya membandingkan klub senegara. Di sini kekuatan klub = kekuatan negaranya + selisih klub itu
terhadap negaranya. Laga Eropa menentukan jarak antarnegara, laga domestik menentukan selisih di dalam negara.
Keduanya ditarik ke rata-rata (prior Gauss), jadi juara liga lemah tidak otomatis dianggap setara klub liga kuat.

    log(gol tuan rumah) = dasar + kandang + serang[tuan rumah] - tahan[tamu]
    log(gol tamu)       = dasar           + serang[tamu]       - tahan[tuan rumah]
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping

import numpy as np

from ..common.config import CrossLeagueCfg
from ..common.schemas import Match, Sport
from .base import Prediction, ProbabilityModel
from .poisson import PoissonModel, outcome_probabilities, score_matrix

_BASE, _HOME, _EURO = 0, 1, 2  # tiga koefisien pertama
OTHER = "?"  # negara yang tidak diketahui


class CrossLeagueModel(ProbabilityModel):
    name = "poisson-antarliga"

    def __init__(self, cfg: CrossLeagueCfg, countries: Mapping[str, str], european: set[str] | frozenset[str],
                 history_days: int = 900):
        super().__init__(Sport.SOCCER, history_days)
        self.cfg = cfg
        self.countries = dict(countries)  # tim -> negara
        self.european = frozenset(european)  # kode kompetisi antarnegara
        self._team: dict[str, int] = {}
        self._country: dict[str, int] = {}
        self._theta = np.zeros(3)
        self._hessian = np.eye(3)
        self.rho = 0.0

    # ---------- letak parameter: [dasar, kandang, eropa, serang tim.., tahan tim.., serang negara.., tahan negara..]
    def _columns(self, team: np.ndarray, country: np.ndarray, attack: bool) -> tuple[np.ndarray, np.ndarray]:
        teams, countries = len(self._team), len(self._country)
        start_team = 3 if attack else 3 + teams
        start_country = 3 + 2 * teams + (0 if attack else countries)
        return start_team + team, start_country + country

    def _fit(self, data: list[Match], as_of: datetime) -> None:
        teams = sorted({m.home_team for m in data} | {m.away_team for m in data})
        self._team = {team: i for i, team in enumerate(teams)}
        names = [self.countries.get(team, OTHER) for team in teams]
        self._country = {name: i for i, name in enumerate(sorted(set(names)))}
        self.rho = 0.0
        size = 3 + 2 * len(teams) + 2 * len(self._country)
        self._theta, self._hessian = np.zeros(size), np.eye(size)
        if not data:
            return
        of_team = np.array([self._country[name] for name in names])
        h = np.array([self._team[m.home_team] for m in data])
        a = np.array([self._team[m.away_team] for m in data])
        goals = np.array([m.home_score for m in data] + [m.away_score for m in data], dtype=float)
        euro = np.array([m.league in self.european for m in data], dtype=float)
        age = np.array([(as_of - m.kickoff).total_seconds() / 86400 for m in data])
        weight = np.power(0.5, age / self.cfg.half_life_days) * np.where(euro > 0, self.cfg.european_weight, 1.0)
        w = np.concatenate([weight, weight])

        # Tiap baris (gol satu tim pada satu laga) hanya menyentuh tujuh koefisien.
        n = len(data)
        scorer, opponent = np.concatenate([h, a]), np.concatenate([a, h])
        attack_team, attack_country = self._columns(scorer, of_team[scorer], True)
        defence_team, defence_country = self._columns(opponent, of_team[opponent], False)
        one = np.ones(2 * n)
        columns = np.stack([np.full(2 * n, _BASE), np.full(2 * n, _HOME), np.full(2 * n, _EURO),
                            attack_team, attack_country, defence_team, defence_country])
        values = np.stack([one, np.concatenate([np.ones(n), np.zeros(n)]), np.concatenate([euro, euro]),
                           one, one, -one, -one])
        precision = np.full(size, 1e-6)
        precision[3:3 + 2 * len(teams)] = 1 / self.cfg.team_sd ** 2
        precision[3 + 2 * len(teams):] = 1 / self.cfg.country_sd ** 2

        theta = np.zeros(size)
        theta[_BASE] = np.log(max(float((w * goals).sum() / w.sum()), 0.1))

        def objective(t: np.ndarray) -> float:
            eta = (t[columns] * values).sum(axis=0)
            return float((w * (np.exp(eta) - goals * eta)).sum() + 0.5 * (precision * t * t).sum())

        pairs = (columns[:, None, :] * size + columns[None, :, :]).ravel()
        products = values[:, None, :] * values[None, :, :]
        current = objective(theta)
        for _ in range(50):
            rate = np.exp((theta[columns] * values).sum(axis=0))
            gradient = np.bincount(columns.ravel(), (values * (w * (rate - goals))).ravel(), size) + precision * theta
            hessian = np.bincount(pairs, (products * (w * rate)).ravel(), size * size).reshape(size, size)
            hessian[np.diag_indices(size)] += precision
            step = np.linalg.solve(hessian, gradient)
            scale = 1.0
            while (value := objective(theta - scale * step)) > current + 1e-9 and scale > 1e-4:
                scale /= 2
            theta, current = theta - scale * step, value
            if np.abs(scale * step).max() < 1e-7:
                break
        self._theta, self._hessian = theta, hessian
        if self.cfg.dixon_coles:
            rate = np.exp((theta[columns] * values).sum(axis=0))
            self.rho = PoissonModel._fit_rho(rate[:n], rate[n:], goals[:n], goals[n:], weight)

    # ---------- kekuatan tim
    def _mix(self, teams: list[str]) -> np.ndarray:
        """Baris linear: [dasar + eropa, kandang, serang tiap tim, tahan tiap tim] terhadap semua koefisien."""
        rows = np.zeros((2 + 2 * len(teams), self._theta.size))
        rows[0, _BASE] = rows[0, _EURO] = 1
        rows[1, _HOME] = 1
        for k, team in enumerate(teams):
            i, c = self._team.get(team), self._country.get(self.countries.get(team, OTHER))
            for attack, row in ((True, 2 + k), (False, 2 + len(teams) + k)):
                start_team, start_country = self._columns(np.array(0), np.array(0), attack)
                if i is not None:
                    rows[row, start_team + i] = 1
                if c is not None:
                    rows[row, start_country + c] = 1
        return rows

    def ratings(self, teams: list[str]) -> np.ndarray:
        """Nilai terbaik: [dasar, kandang, serang.., tahan..] untuk laga Eropa."""
        return self._mix(teams) @ self._theta

    def rating_draws(self, teams: list[str], n: int, rng: np.random.Generator) -> np.ndarray:
        """`n` contoh kekuatan yang sama-sama masuk akal menurut data (ketidakpastian rating), bentuk (n, 2 + 2T)."""
        rows = self._mix(teams)
        covariance = rows @ np.linalg.solve(self._hessian, rows.T)
        covariance = (covariance + covariance.T) / 2 + 1e-12 * np.eye(len(rows))
        return rows @ self._theta + rng.standard_normal((n, len(rows))) @ np.linalg.cholesky(covariance).T

    def expected_goals(self, home: str, away: str, neutral: bool = False) -> tuple[float, float]:
        base, ground, attack_h, attack_a, defence_h, defence_a = self.ratings([home, away])
        edge = 0.0 if neutral else ground
        return float(np.exp(base + edge + attack_h - defence_a)), float(np.exp(base + attack_a - defence_h))

    def predict(self, home: str, away: str, when: datetime, neutral: bool = False) -> Prediction:
        lambda_home, lambda_away = self.expected_goals(home, away, neutral)
        matrix = score_matrix(lambda_home, lambda_away, self.rho, self.cfg.max_goals)
        return self._prediction(outcome_probabilities(matrix), home, away)
