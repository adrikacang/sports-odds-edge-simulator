"""Taruhan virtual pilihan pengguna: aturan model dilewati, batas modal tetap berlaku."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from audit_helpers import NOW, make_service
from edge_sim.common.schemas import ManualPick, Sport
from edge_sim.data_sources.history import LeagueData, make_match
from edge_sim.web.app import create_app
from test_n8n_flow import MATCH, history

OTHER = make_match("LALIGA", Sport.SOCCER, NOW + timedelta(hours=16), "Barcelona", "Levante")
NBA = make_match("NBA", Sport.BASKETBALL, NOW + timedelta(hours=20), "Boston Celtics", "Miami Heat")


@pytest.fixture
def clock():
    return [NOW]


@pytest.fixture
def service(tmp_path, monkeypatch, clock):
    live = make_service(tmp_path, monkeypatch, clock)
    live.history.save(LeagueData(league="LALIGA", matches=[*history(), MATCH, OTHER]))
    live.ledger.upsert_matches([NBA])
    live.set_odds(MATCH.match_id, 1.08, 9.0, 30.0)  # pasar sudah sangat yakin: tuan rumah tidak layak menurut model
    return live


def place(service, selection="home", stake=50_000, match=MATCH):
    return service.place_bets(manual=[ManualPick(match_id=match.match_id, selection=selection, stake=stake)])


def test_a_pick_against_the_model_is_still_recorded(service):
    assert service.view(MATCH)["evaluation"]["edges"]["home"] < 0

    result = place(service)
    decision, = result["decisions"]
    assert (decision["action"], decision["reason_code"], decision["stake"]) == ("bet", "manual", 50_000)
    assert decision["edge"] < 0 and "dipasang manual" in decision["alasan"]

    bet, = result["account"]["bets"]
    assert (bet["selection"], bet["odds"], bet["status"], bet["source"]) == ("home", 1.08, "pending", "manual")
    assert result["account"]["open_exposure"] == 50_000
    assert service.view(MATCH)["bet"]["source"] == "manual"


@pytest.mark.parametrize("stake, code", [(9_999, "stake"), (200_001, "max_stake"), (200_000, "manual")])
def test_manual_amount_respects_the_per_bet_limits(service, stake, code):
    decision, = place(service, stake=stake)["decisions"]
    assert decision["reason_code"] == code
    assert len(service.account()["bets"]) == (code == "manual")


def test_manual_amount_respects_the_daily_limit(service):
    service.settings.risk.max_daily_exposure_pct = 0.03  # 300.000 per hari
    service.set_odds(OTHER.match_id, 1.5, 4.5, 7.0)
    assert place(service, stake=200_000)["decisions"][0]["action"] == "bet"
    decision, = place(service, stake=100_001, match=OTHER)["decisions"]
    assert decision["reason_code"] == "exposure" and "100.000" in decision["alasan"]
    assert place(service, stake=100_000, match=OTHER)["decisions"][0]["action"] == "bet"


def test_manual_pick_is_held_while_the_daily_stop_loss_is_active(service, clock):
    service.settings.risk.daily_stop_loss_pct = 0.005  # 50.000
    place(service, selection="away", stake=100_000)
    clock[0] = NOW + timedelta(minutes=5)
    service.ledger.settle_match(MATCH.model_copy(update={"home_score": 2, "away_score": 0}), clock[0])
    service.set_odds(OTHER.match_id, 1.5, 4.5, 7.0)
    assert place(service, match=OTHER)["decisions"][0]["reason_code"] == "stop_loss"


def test_manual_pick_needs_an_open_match_with_odds(service, clock):
    assert place(service, match=OTHER)["decisions"][0]["alasan"] == "belum ada odds"
    service.set_odds(NBA.match_id, 1.9, None, 1.95)
    assert place(service, "draw", match=NBA)["decisions"][0]["reason_code"] == "data", "basket tidak punya seri"

    assert place(service)["decisions"][0]["action"] == "bet"
    assert place(service, "away")["decisions"][0]["reason_code"] == "duplicate"
    service.set_odds(OTHER.match_id, 1.5, 4.5, 7.0)
    clock[0] = OTHER.kickoff
    assert place(service, match=OTHER)["decisions"][0]["reason_code"] == "started"
    assert len(service.account()["bets"]) == 1


def test_a_pick_above_the_maximum_edge_is_left_to_the_user(service):
    service.settings.risk.max_edge = 0.20
    service.set_odds(MATCH.match_id, 2.0, 3.6, 3.9)  # edge tuan rumah jauh di atas 20%
    assert service.place_bets([MATCH.match_id])["decisions"][0]["reason_code"] == "max_edge"
    assert place(service)["decisions"][0]["action"] == "bet"


def test_a_match_the_model_cannot_rate_can_still_be_picked(service):
    service.set_odds(NBA.match_id, 1.9, None, 1.95)
    decision, = place(service, "away", match=NBA)["decisions"]
    assert decision["action"] == "bet" and decision["p_model"] is None
    assert "model belum bisa menilai" in decision["alasan"]


def test_manual_bets_do_not_mix_with_the_model_results(service):
    service.set_odds(OTHER.match_id, 2.2, 3.4, 3.4)
    assert service.place_bets([OTHER.match_id])["decisions"][0]["action"] == "bet"
    place(service, selection="away", stake=50_000)
    for match in (MATCH, OTHER):
        service.ledger.settle_match(match.model_copy(update={"home_score": 2, "away_score": 0}), NOW)
    summary = service.account()["summary"]
    model, manual = summary["by_source"]["model"], summary["by_source"]["manual"]
    assert (model["n_bets"], model["wins"], manual["n_bets"], manual["wins"]) == (1, 1, 1, 0)
    assert manual["roi"] == -1 and model["roi"] == pytest.approx(1.2)
    assert summary["profit"] == pytest.approx(model["profit"] + manual["profit"])


def test_api_accepts_manual_picks_and_rejects_bad_input(service):
    client = TestClient(create_app(service))
    pick = {"match_id": MATCH.match_id, "selection": "home", "stake": 50_000}
    assert client.post("/api/bets", json={"match_ids": []}).status_code == 422
    assert client.post("/api/bets", json={"manual": [{**pick, "selection": "Leeds"}]}).status_code == 422
    assert client.post("/api/bets", json={"manual": [{**pick, "stake": -1}]}).status_code == 422
    assert client.post("/api/bets", json={"manual": [{**pick, "match_id": "tidak-ada"}]}).status_code == 404
    reply = client.post("/api/bets", json={"manual": [pick]})
    assert reply.status_code == 200 and reply.json()["account"]["bets"][0]["source"] == "manual"


def test_model_rejection_says_how_much_was_calculated(service):
    service.set_odds(OTHER.match_id, 2.2, 3.4, 3.4)
    service.settings.risk.min_stake = 500_000
    decision, = service.place_bets([OTHER.match_id])["decisions"]
    assert decision["alasan"] == "jumlah hitungan 200.000 di bawah minimum 500.000 per taruhan"
