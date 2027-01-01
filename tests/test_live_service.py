"""Jadwal yang dilihat layanan: laga tunda disembunyikan, dan kredit API odds tidak terbuang."""

from __future__ import annotations

from datetime import timedelta

from audit_helpers import NOW, cand, make_service
from edge_sim.common.schemas import Sport
from edge_sim.data_sources.history import LeagueData, fixture_key, make_match


class Reply:
    def __init__(self, text):
        self.text, self.headers = text, {}


def soccer(league, days_ahead, home, away):
    return make_match(league, Sport.SOCCER, NOW + timedelta(days=days_ahead), home, away)


def test_postponed_match_does_not_come_back_from_the_ledger(tmp_path, monkeypatch):
    """Lembar Excel mencatat laga di ledger; setelah ditunda, catatan itu tidak boleh menghidupkannya lagi."""
    service = make_service(tmp_path, monkeypatch, [NOW])
    match = soccer("LALIGA", 1, "Sevilla", "Levante")
    service.ledger.upsert_matches([match])
    assert service.upcoming_matches("LALIGA", 2) == [match]
    service.history.save(LeagueData(league="LALIGA", postponed=[fixture_key(match)]))
    assert service.upcoming_matches("LALIGA", 2) == []


def test_recorded_bet_stays_in_the_list_until_it_is_scored(tmp_path, monkeypatch):
    """Setelah kickoff, taruhan yang belum dinilai tetap tampil di Excel."""
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    match = soccer("EPL", 0.125, "Arsenal", "Chelsea")
    service.decide([cand(match.match_id, match.home_team, match.away_team, match.kickoff)], record=True)
    rows = service.picks(record=False)["rows"]
    assert [(r["home"], r["status"]) for r in rows] == [("Arsenal", "dicatat")]
    clock[0] = match.kickoff + timedelta(minutes=30)
    later = service.picks(record=False)["rows"]
    assert later == [{**rows[0], "status": "menunggu hasil"}]
    service.ledger.settle_match(match.model_copy(update={"home_score": 1, "away_score": 0}), clock[0])
    assert service.picks(record=False)["rows"] == []


def test_odds_credits_are_only_spent_on_leagues_with_matches_soon(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    monkeypatch.setenv("ODDS_API_KEY", "kunci-uji")
    called = []

    def fetch(url, **kwargs):
        called.append(url.split("/sports/")[1].split("/")[0])
        return Reply("[]")

    service.fetch = fetch
    service.history.save(LeagueData(league="EPL", matches=[soccer("EPL", 0.5, "Arsenal", "Chelsea")]))
    service.history.save(LeagueData(league="LALIGA", matches=[soccer("LALIGA", 5, "Sevilla", "Levante")]))
    service.candidates(days=1)
    # La Liga baru main 5 hari lagi. Championship, NBA, dan UCL belum punya jadwal, jadi tetap ditanyakan.
    assert sorted(called) == ["basketball_nba", "soccer_efl_champ", "soccer_epl", "soccer_uefa_champs_league"]
    called.clear()
    service.candidates(days=6)
    assert called == ["soccer_spain_la_liga"], "liga lain masih memakai cache"
