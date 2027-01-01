"""Generator data SINTETIS (tim fiktif) untuk mencoba sistem tanpa API.

Hasil pada data ini TIDAK membuktikan apa pun tentang pasar nyata: kualitas pasar, dampak cedera,
dan seberapa cepat odds menyerap berita semuanya ditentukan oleh generator ini sendiri.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

from ..common.schemas import Match, NewsSignal, OddsQuote, Sport
from ..models.poisson import outcome_probabilities, score_matrix
from .csv_dataset import Dataset

SOCCER_LEAGUES = {"EPL-SIM": 20, "ISL-SIM": 18}
BASKET_LEAGUES = {"NBA-SIM": 16}
SEASONS = (2024, 2025)

_PREFIX = ["North", "River", "Iron", "Silver", "Harbor", "Stone", "Oak", "Falcon", "Cedar", "Amber",
           "Crown", "Lake", "Summit", "Bridge", "Maple", "Ember", "Coral", "Granite", "Willow", "Dawn"]
_SUFFIX = {"EPL-SIM": "United", "ISL-SIM": "Nusantara", "NBA-SIM": "Hawks"}


def _round_robin(teams: list[str]) -> list[list[tuple[str, str]]]:
    order = teams[:]
    rounds = []
    for r in range(len(order) - 1):
        pairs = [(order[i], order[-1 - i]) for i in range(len(order) // 2)]
        rounds.append([(a, b) if r % 2 == 0 else (b, a) for a, b in pairs])
        order = [order[0]] + [order[-1]] + order[1:-1]
    return rounds


def _schedule(league: str, teams: list[str], season: int, rng) -> list[tuple[datetime, str, str]]:
    first = _round_robin(teams)
    second = [[(b, a) for a, b in pairs] for pairs in first]
    if league in BASKET_LEAGUES:
        rounds = first + second + first + second
        start, step = datetime(season, 10, 22, 0, 0, tzinfo=timezone.utc), 185 / len(rounds)
    else:
        rounds = first + second
        start, step = datetime(season, 8, 10, 12, 0, tzinfo=timezone.utc), 280 / len(rounds)
    games = []
    for index, pairs in enumerate(rounds):
        day = start + timedelta(days=int(index * step))
        for home, away in pairs:
            kickoff = day + timedelta(days=int(rng.integers(0, 2)), hours=int(rng.integers(0, 9)))
            games.append((kickoff, home, away))
    return games


def _soccer_probs(attack, defence, home, away, boost_home=0.0, boost_away=0.0):
    lambda_home = 1.35 * math.exp(attack[home] + boost_home - defence[away] + 0.12)
    lambda_away = 1.35 * math.exp(attack[away] + boost_away - defence[home] - 0.12)
    return outcome_probabilities(score_matrix(lambda_home, lambda_away, max_goals=10)), lambda_home, lambda_away


def _basket_margin(rating, home, away, boost_home=0.0, boost_away=0.0) -> float:
    return rating[home] + boost_home - rating[away] - boost_away + 2.8


def _noisy(probs: dict[str, float], sigma: float, rng) -> dict[str, float]:
    values = {k: math.log(max(v, 1e-6)) + rng.normal(0, sigma) for k, v in probs.items()}
    total = sum(math.exp(v) for v in values.values())
    return {k: math.exp(v) / total for k, v in values.items()}


def _odds(probs: dict[str, float], margin: float) -> dict[str, float]:
    # Margin dibagi rata (aditif): odds longshot terpangkas relatif lebih banyak.
    share = margin / len(probs)
    return {k: max(1.01, round(1.0 / (v + share), 2)) for k, v in probs.items()}


def generate(seed: int = 2027) -> Dataset:
    rng = np.random.default_rng(seed)
    matches: list[Match] = []
    quotes: dict[str, list[OddsQuote]] = {}
    signals: dict[str, list[NewsSignal]] = {}

    for league, size in {**SOCCER_LEAGUES, **BASKET_LEAGUES}.items():
        sport = Sport.BASKETBALL if league in BASKET_LEAGUES else Sport.SOCCER
        teams = [f"{_PREFIX[i]} {_SUFFIX[league]}" for i in range(size)]
        attack = {t: rng.normal(0, 0.22) for t in teams}
        defence = {t: rng.normal(0, 0.18) for t in teams}
        rating = {t: rng.normal(0, 4.5) for t in teams}

        for season in SEASONS:
            if season != SEASONS[0]:  # kekuatan tim bergeser antar musim
                for t in teams:
                    attack[t] = 0.8 * attack[t] + rng.normal(0, 0.09)
                    defence[t] = 0.8 * defence[t] + rng.normal(0, 0.07)
                    rating[t] = 0.75 * rating[t] + rng.normal(0, 2.0)
            for number, (kickoff, home, away) in enumerate(sorted(_schedule(league, teams, season, rng))):
                match_id = f"{league}:{season}:{number:04d}"

                # Pemain kunci absen pada satu tim (efek nyata terhadap peluang).
                absent_team, size_of_effect = None, 0.0
                if rng.random() < 0.22:
                    absent_team = home if rng.random() < 0.5 else away
                    size_of_effect = rng.uniform(0.35, 1.0)

                if sport is Sport.SOCCER:
                    hit_home = -0.28 * size_of_effect if absent_team == home else 0.0
                    hit_away = -0.28 * size_of_effect if absent_team == away else 0.0
                    healthy, _, _ = _soccer_probs(attack, defence, home, away)
                    truth, lam_h, lam_a = _soccer_probs(attack, defence, home, away, hit_home, hit_away)
                    home_score, away_score = int(rng.poisson(lam_h)), int(rng.poisson(lam_a))
                else:
                    hit_home = -6.0 * size_of_effect if absent_team == home else 0.0
                    hit_away = -6.0 * size_of_effect if absent_team == away else 0.0

                    def win(margin):
                        p = 0.5 * (1 + math.erf(margin / (11.5 * math.sqrt(2))))
                        return {"home": p, "away": 1 - p}

                    healthy = win(_basket_margin(rating, home, away))
                    mean = _basket_margin(rating, home, away, hit_home, hit_away)
                    truth = win(mean)
                    margin = rng.normal(mean, 11.5)
                    points = int(round(abs(margin))) or 1
                    loser = int(round(rng.normal(108, 8)))
                    home_score, away_score = (loser + points, loser) if margin > 0 else (loser, loser + points)

                matches.append(Match(match_id=match_id, league=league, sport=sport, kickoff=kickoff,
                                     home_team=home, away_team=away,
                                     home_score=home_score, away_score=away_score))

                # Pasar: odds keputusan baru menyerap separuh berita; closing menyerap penuh.
                half = {k: 0.5 * healthy[k] + 0.5 * truth[k] for k in truth}
                decision = _odds(_noisy(half, 0.11, rng), 0.05)
                closing = _odds(_noisy(truth, 0.04, rng), 0.045)
                quotes[match_id] = [
                    OddsQuote(match_id=match_id, kind="decision",
                              captured_at=kickoff - timedelta(minutes=90), **decision),
                    OddsQuote(match_id=match_id, kind="closing",
                              captured_at=kickoff - timedelta(minutes=2), **closing),
                ]

                report_team = None
                if absent_team and rng.random() < 0.85:  # tidak semua absen diberitakan
                    report_team, impact = absent_team, -2.0 if size_of_effect > 0.7 else -1.0
                elif not absent_team and rng.random() < 0.03:  # alarm palsu
                    report_team, impact = (home if rng.random() < 0.5 else away), -1.0
                if report_team:
                    signals[match_id] = [
                        NewsSignal(match_id=match_id, team=report_team,
                                   absent_players=[f"Pemain {int(rng.integers(1, 30))}"], impact=impact,
                                   confidence=round(float(rng.uniform(0.55, 0.9)), 2),
                                   sources=["sintetis"],
                                   as_of=kickoff - timedelta(hours=float(round(rng.uniform(2, 30), 1))))
                    ]

    matches.sort(key=lambda m: (m.kickoff, m.match_id))
    return Dataset(matches, quotes, signals)
