from datetime import timedelta

import pytest
from helpers import START, toy_league

from edge_sim.common.config import ModelCfg
from edge_sim.common.schemas import Sport
from edge_sim.models import build_model, model_confidence
from edge_sim.models.poisson import outcome_probabilities, score_matrix

CFG = ModelCfg()
SOCCER = toy_league()
BASKET = toy_league(sport=Sport.BASKETBALL)
AS_OF = START + timedelta(days=400)


def test_score_matrix_is_a_distribution():
    matrix = score_matrix(1.5, 1.5)
    probs = outcome_probabilities(matrix)
    assert matrix.sum() == pytest.approx(1)
    assert probs["home"] == pytest.approx(probs["away"])


def test_poisson_example_from_design():
    probs = outcome_probabilities(score_matrix(1.8, 1.0, max_goals=15))
    assert probs["home"] == pytest.approx(0.561, abs=0.001)
    assert probs["draw"] == pytest.approx(0.231, abs=0.001)


def test_dixon_coles_negative_rho_adds_draws():
    plain = outcome_probabilities(score_matrix(1.4, 1.1))["draw"]
    corrected = outcome_probabilities(score_matrix(1.4, 1.1, rho=-0.1))["draw"]
    assert corrected > plain


@pytest.mark.parametrize("name", ["poisson", "elo", "logistic"])
def test_soccer_models_rank_strong_team_higher(name):
    model = build_model(name, Sport.SOCCER, CFG).fit(SOCCER, AS_OF)
    strong = model.predict("Alfa", "Zulu", AS_OF).probs
    weak = model.predict("Zulu", "Alfa", AS_OF).probs
    assert sum(strong.values()) == pytest.approx(1)
    assert set(strong) == {"home", "draw", "away"}
    assert strong["home"] > 0.55 > weak["home"]


@pytest.mark.parametrize("name", ["elo", "logistic"])
def test_basketball_models_are_two_way(name):
    model = build_model(name, Sport.BASKETBALL, CFG).fit(BASKET, AS_OF)
    probs = model.predict("Alfa", "Zulu", AS_OF).probs
    assert set(probs) == {"home", "away"} and probs["home"] > 0.75


@pytest.mark.parametrize("name", ["poisson", "elo", "logistic"])
def test_fit_ignores_everything_from_the_cutoff_onwards(name):
    cutoff = SOCCER[40].kickoff
    past_only = [m for m in SOCCER if m.kickoff < cutoff]
    a = build_model(name, Sport.SOCCER, CFG).fit(past_only, cutoff).predict("Alfa", "Echo", cutoff)
    b = build_model(name, Sport.SOCCER, CFG).fit(SOCCER, cutoff).predict("Alfa", "Echo", cutoff)
    assert a == b


def test_unknown_team_has_zero_confidence():
    model = build_model("poisson", Sport.SOCCER, CFG).fit(SOCCER, AS_OF)
    prediction = model.predict("Tim Baru", "Alfa", AS_OF)
    assert model_confidence(prediction, Sport.SOCCER, CFG) == 0


def test_poisson_rejects_basketball():
    with pytest.raises(ValueError):
        build_model("poisson", Sport.BASKETBALL, CFG)
