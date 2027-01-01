"""Liga Champions di aplikasi: prediksi juara lewat API dan Excel, serta taruhan pada pasangan yang bertemu dua kali."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from audit_helpers import cand, make_service
from edge_sim.common.schemas import Sport
from edge_sim.data_sources.history import LeagueData, make_match, merge_matches
from edge_sim.models.cross_league import CrossLeagueModel
from edge_sim.web.app import create_app
from test_champions_league import MATCHES
from test_live_service import Reply

NEW_YEAR = datetime(2026, 1, 1, 5, tzinfo=timezone.utc)
TEAM_FIELDS = {"team", "rank", "played", "points", "goal_diff", "p_top8", "p_r16", "p_qf", "p_sf", "p_final",
               "p_title", "fair_odds", "history_matches"}


@pytest.fixture
def service(tmp_path, monkeypatch):
    """Musim 2025/26 yang asli, dilihat pada 1 Januari 2026 (108 dari 144 laga fase liga selesai)."""
    service = make_service(tmp_path, monkeypatch, [NEW_YEAR])
    known = [m if m.kickoff < NEW_YEAR else m.model_copy(update={"home_score": None, "away_score": None, "winner": None})
             for m in MATCHES if m.kickoff < datetime(2026, 2, 1, tzinfo=timezone.utc)]
    service.history.save(LeagueData(league="UCL", updated_at=NEW_YEAR, matches=known))
    return service


def test_champion_endpoint(service):
    client = TestClient(create_app(service))
    body = client.get("/api/champion").json()
    assert (body["league"], body["season"], body["stage"]) == ("UCL", "2025/26", "league")
    assert body["stage_label"] == "Fase liga: 108 dari 144 laga selesai"
    assert body["next_kickoff"].startswith("2026-01-20") and body["champion"] is None
    teams = body["teams"]
    assert len(teams) == 36 and set(teams[0]) == TEAM_FIELDS
    assert [t["p_title"] for t in teams] == sorted((t["p_title"] for t in teams), reverse=True)
    assert sum(t["p_title"] for t in teams) == pytest.approx(1)
    assert teams[0]["fair_odds"] == pytest.approx(1 / teams[0]["p_title"])
    assert client.get("/api/champion").json() == body, "hasil yang sama dipakai selama datanya tidak berubah"
    assert client.get("/api/champion", params={"league": "EPL"}).status_code == 400


def test_champion_numbers_stay_the_same_within_a_day(service):
    morning = service.champion()["teams"]
    service.now = lambda: NEW_YEAR + timedelta(hours=9)
    service._models.clear(), service._champions.clear()  # seperti proses lain (terminal, Excel)
    assert service.champion()["teams"] == morning


def test_champion_without_data_explains_what_to_do(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NEW_YEAR])
    body = TestClient(create_app(service)).get("/api/champion").json()
    assert body["teams"] == [] and "belum lengkap" in body["note"]


def test_ucl_uses_the_cross_league_model(service):
    model = service.model_for("UCL")
    assert isinstance(model, CrossLeagueModel)
    assert model.european == {"UCL", "UEL", "UECL"}
    upcoming = next(m for m in service.schedule("UCL") if m.kickoff > NEW_YEAR)
    prediction, name = service.predict(upcoming)
    assert name == "poisson-antarliga" and sum(prediction.probs.values()) == pytest.approx(1)


def test_domestic_league_decides_the_country_of_a_club(service):
    service.history.save(LeagueData(league="LIGUE1", updated_at=NEW_YEAR, matches=[
        make_match("LIGUE1", Sport.SOCCER, NEW_YEAR - timedelta(days=5), "AS Monaco FC", "RC Lens", 1, 1)]))
    service.history.save(service.history.load("UCL").model_copy(update={"countries": {"Monaco": "MCO", "Arsenal": "ENG"}}))
    countries = service.model_for("UCL").countries
    assert countries["Monaco"] == "FRA" and countries["Arsenal"] == "ENG"


def test_excel_has_a_champion_sheet(service, tmp_path):
    path = tmp_path / "pilihan.xlsx"
    service.export_picks(path, record=False)
    sheet = load_workbook(path)["Juara UCL"]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    header = next(i for i, row in enumerate(rows) if row[0] == "Klub")
    table = [row for row in rows[header + 1:] if row[0]]
    favorite = service.champion()["teams"][0]
    assert len(table) == 36 and table[0][0] == favorite["team"]
    assert table[0][3] == pytest.approx(favorite["p_title"]) and table[0][4] == pytest.approx(favorite["fair_odds"])
    first = header + 2
    assert table[0][5] is None and table[0][6] == f'=IF(ISNUMBER(F{first}),D{first}*F{first}-1,"")'


def test_bet_from_the_league_phase_does_not_block_the_knockout_match(service):
    """Real Madrid v Man City: 10 Desember (fase liga) dan 11 Maret (16 besar) adalah dua laga berbeda."""
    def match(year, month, day):
        return make_match("UCL", Sport.SOCCER, datetime(year, month, day, 20, tzinfo=timezone.utc),
                          "Real Madrid", "Manchester City")

    january = match(2026, 1, 20)
    decision = service.decide([cand(january.match_id, "Real Madrid", "Manchester City", january.kickoff, league="UCL")])[0]
    assert decision.action == "bet"
    bets = service._bets(service.account_row().id)
    assert service._existing_bet(bets, match(2026, 1, 28)), "dijadwal ulang di fase yang sama"
    assert service._existing_bet(bets, match(2026, 3, 11)) is None


@pytest.mark.parametrize("day,asked", [((2026, 1, 20), True), ((2026, 2, 24), False)])
def test_knockout_scores_never_come_from_the_odds_api(tmp_path, monkeypatch, day, asked):
    """Skornya sudah termasuk perpanjangan waktu, padahal 1X2 dinilai pada menit ke-90."""
    kickoff = datetime(*day, 20, tzinfo=timezone.utc)
    clock = [kickoff - timedelta(hours=5)]
    service = make_service(tmp_path, monkeypatch, clock)
    service.decide([cand("UCL:uji", "Juventus", "Galatasaray", kickoff, league="UCL")])
    monkeypatch.setenv("ODDS_API_KEY", "kunci-uji")
    urls = []

    def fetch(url, **kwargs):
        urls.append(url)
        return Reply(json.dumps([{
            "id": "x", "commence_time": kickoff.isoformat(), "completed": True, "home_team": "Juventus",
            "away_team": "Galatasaray", "scores": [{"name": "Juventus", "score": "3"},
                                                   {"name": "Galatasaray", "score": "2"}]}]))

    service.fetch = fetch
    clock[0] = kickoff + timedelta(hours=6)
    settled = service.check_scores()["settled"]
    assert any("/scores" in url for url in urls) is asked and bool(settled) is asked


def test_manual_score_keeps_what_is_known_about_the_final():
    final = make_match("UCL", Sport.SOCCER, datetime(2026, 5, 30, 16, tzinfo=timezone.utc), "PSG", "Arsenal", 1, 1)
    known = final.model_copy(update={"neutral": True, "winner": "home"})
    assert merge_matches([known], [final]) == [known]
    unplayed = final.model_copy(update={"home_score": None, "away_score": None})
    assert merge_matches([known], [unplayed]) == [known]
    corrected = final.model_copy(update={"home_score": 2})
    assert merge_matches([known], [corrected])[0].winner is None, "skor dikoreksi, jadi pemenang lama tidak berlaku"
