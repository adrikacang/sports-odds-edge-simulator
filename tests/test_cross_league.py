"""Model antarliga: laga domestik mengukur klub, laga Eropa mengukur jarak antarnegara."""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest

from edge_sim.common.config import CrossLeagueCfg
from edge_sim.common.schemas import Match, Sport
from edge_sim.models.cross_league import CrossLeagueModel
from helpers import START, toy_league

AS_OF = START + timedelta(days=200)
STRONG, WEAK = "Kuat", "Lemah"


def country(name):
    """Liga domestik yang persis sama di dua negara; hanya nama klubnya berbeda."""
    return [m.model_copy(update={"league": name, "match_id": f"{name}:{m.match_id}",
                                 "home_team": f"{name} {m.home_team}", "away_team": f"{name} {m.away_team}"})
            for m in toy_league()]


def europe(count=12):
    """Tiga klub papan tengah dari tiap negara bertemu; klub negara kuat selalu menang."""
    clubs = ("Bravo", "Charlie", "Delta")
    return [Match(match_id=f"E:{i}", league="EURO", sport=Sport.SOCCER, kickoff=START + timedelta(days=40 + 5 * i),
                  home_team=f"{STRONG if i % 2 else WEAK} {clubs[i % 3]}",
                  away_team=f"{WEAK if i % 2 else STRONG} {clubs[(i + 1) % 3]}",
                  home_score=3 if i % 2 else 0, away_score=0 if i % 2 else 2) for i in range(count)]


DOMESTIC = country(STRONG) + country(WEAK)
COUNTRIES = {team: m.league for m in DOMESTIC for team in (m.home_team, m.away_team)}


def fit(matches, when=AS_OF):
    return CrossLeagueModel(CrossLeagueCfg(), COUNTRIES, {"EURO"}).fit(matches, when)


def home_chance(model, home, away):
    return model.predict(home, away, AS_OF, neutral=True).probs["home"]


def test_european_results_lift_every_club_of_the_stronger_country():
    even, informed = fit(DOMESTIC), fit(DOMESTIC + europe())
    pair = f"{STRONG} Alfa", f"{WEAK} Alfa"  # dua juara yang belum pernah main di Eropa
    assert home_chance(even, *pair) == pytest.approx(1 - home_chance(even, *pair[::-1])
                                                     - even.predict(*pair, AS_OF, neutral=True).probs["draw"])
    assert home_chance(informed, *pair) > home_chance(even, *pair) + 0.1


def test_domestic_strength_still_separates_clubs():
    model = fit(DOMESTIC + europe())
    assert home_chance(model, f"{STRONG} Alfa", f"{WEAK} Bravo") > home_chance(model, f"{STRONG} Zulu", f"{WEAK} Bravo")


def test_neutral_ground_has_no_home_advantage():
    model = fit(DOMESTIC + europe())
    a, b = f"{STRONG} Bravo", f"{WEAK} Charlie"
    first, second = (model.predict(*pair, AS_OF, neutral=True).probs for pair in ((a, b), (b, a)))
    assert sum(first.values()) == pytest.approx(1)
    assert first["home"] == pytest.approx(second["away"]) and first["draw"] == pytest.approx(second["draw"])


def test_fit_ignores_everything_from_the_cutoff_onwards():
    everything = DOMESTIC + europe()
    cutoff = START + timedelta(days=70)
    past = [m for m in everything if m.kickoff < cutoff]
    a, b = fit(past, cutoff), fit(everything, cutoff)
    teams = [f"{STRONG} Alfa", f"{WEAK} Zulu"]
    assert np.array_equal(a.ratings(teams), b.ratings(teams))


def test_rating_draws_are_centred_and_wider_for_unknown_clubs():
    model = fit(DOMESTIC + europe())
    teams = [f"{STRONG} Alfa", f"{STRONG} Bravo"]
    draws = model.rating_draws(teams, 20_000, np.random.default_rng(1))
    assert draws.mean(axis=0) == pytest.approx(model.ratings(teams), abs=0.01)
    spread = draws[:, 2:].std(axis=0)
    assert (spread > 0.03).all() and (spread < 0.5).all()


def test_club_without_matches_has_no_confidence():
    prediction = fit(DOMESTIC).predict("Klub Baru", f"{STRONG} Alfa", AS_OF)
    assert prediction.home_matches == 0 and prediction.away_matches > 0
