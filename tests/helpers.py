"""Data uji kecil yang deterministik."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from edge_sim.common.schemas import Candidate, Match, Sport

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2025, 8, 1, 14, 0, tzinfo=timezone.utc)


def toy_league(rounds: int = 6, sport: Sport = Sport.SOCCER, seed: int = 7) -> list[Match]:
    """Enam tim; 'Alfa' jelas terkuat, 'Zulu' terlemah."""
    rng = random.Random(seed)
    strength = {"Alfa": 2.4, "Bravo": 1.6, "Charlie": 1.4, "Delta": 1.2, "Echo": 1.0, "Zulu": 0.5}
    teams = list(strength)
    matches, day = [], 0
    for r in range(rounds):
        for i, home in enumerate(teams):
            for away in teams[i + 1 :]:
                h, a = (home, away) if r % 2 == 0 else (away, home)
                day += 1
                if sport is Sport.SOCCER:
                    hs = min(9, int(rng.gammavariate(strength[h] * 1.15 / strength[a] ** 0.4 * 2, 0.5)))
                    as_ = min(9, int(rng.gammavariate(strength[a] / strength[h] ** 0.4 * 2, 0.5)))
                else:
                    edge = (strength[h] - strength[a]) * 10 + 3
                    margin = int(round(rng.gauss(edge, 10))) or 1
                    hs, as_ = 100 + max(margin, 0), 100 + max(-margin, 0)
                kickoff = START + timedelta(days=day)
                matches.append(
                    Match(match_id=f"T:{day}", league="T", sport=sport, kickoff=kickoff,
                          home_team=h, away_team=a, home_score=hs, away_score=as_)
                )
    return matches


def candidate(match_id="M1", selection="home", p=0.56, odds=1.90, confidence=1.0, minutes=0, **extra) -> Candidate:
    return Candidate(
        match_id=match_id, league="T", sport=Sport.SOCCER, kickoff=START + timedelta(minutes=minutes),
        home_team="A", away_team="B", selection=selection, odds=odds, p_model=p,
        confidence=confidence, **extra,
    )
