"""Kedua workflow n8n dijalankan langkah demi langkah terhadap layanan asli (tanpa Docker dan tanpa jaringan)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import permutations

import httpx
import pytest
from fastapi.testclient import TestClient

from audit_helpers import NOW, make_service
from edge_sim.__main__ import _daily
from edge_sim.common.schemas import NewsSignal, Sentiment, Sport
from edge_sim.data_sources.history import LeagueData, make_match
from edge_sim.decision import api as decision_api
from edge_sim.news import api as news_api
from edge_sim.news.harness import NewsRunResult
from edge_sim.odds import service as odds_api
from helpers import ROOT
from n8n_runner import run_workflow

FLOWS = ROOT / "n8n" / "workflows"
TEAMS = ["Real Madrid", "Barcelona", "Sevilla", "Valencia", "Getafe", "Osasuna", "Levante", "Elche"]
MATCH = make_match("LALIGA", Sport.SOCCER, NOW + timedelta(hours=14), "Real Madrid", "Elche")


class FakeHarness:
    """Pengganti LLM: satu sinyal berita per laga, dan sentimen yang bisa diatur."""

    sentiment = (0.5, 0.0)

    def get_match_signals(self, match, force=False):
        return NewsRunResult(llm_calls=1, signals=[NewsSignal(
            match_id=match.match_id, team=match.home_team, absent_players=["Pemain A"], impact=-1, confidence=0.8,
            sources=["https://contoh.test/berita"], as_of=NOW)])

    def get_sentiment(self, match):
        home, away = self.sentiment
        return Sentiment(match_id=match.match_id, home=home, away=away, sources=["https://contoh.test/a"], as_of=NOW)


class BrokenSentiment:
    """Odds Service yang gagal hanya pada langkah validasi sentimen."""

    def __init__(self, client):
        self.client = client

    def request(self, method, url, **kwargs):
        if url.startswith("/sentiment"):
            return httpx.Response(500, text="rusak")
        return self.client.request(method, url, **kwargs)


def history():
    """Dua musim; tim yang lebih atas di TEAMS selalu menang 2-0."""
    matches = []
    for season in (2024, 2025):
        start = datetime(season, 9, 1, 19, tzinfo=timezone.utc)
        for day, (home, away) in enumerate(permutations(TEAMS, 2)):
            strong = TEAMS.index(home) < TEAMS.index(away)
            matches.append(make_match("LALIGA", Sport.SOCCER, start + timedelta(days=4 * day), home, away,
                                      *((2, 0) if strong else (0, 2))))
    return matches


@pytest.fixture
def clients(tmp_path, monkeypatch):
    # Seperti di Docker: tiap layanan punya objek sendiri, tetapi berbagi ledger dan folder data.
    odds, decision = (make_service(tmp_path, monkeypatch, [NOW]) for _ in range(2))
    odds.history.save(LeagueData(league="LALIGA", matches=[*history(), MATCH]))
    odds.history.sleep = lambda seconds: None  # jeda sopan ke TheSportsDB tidak perlu di test
    odds._harness = FakeHarness()
    monkeypatch.setitem(news_api.app.dependency_overrides, news_api.get_harness, FakeHarness)
    return {"odds:8001": TestClient(odds_api.create_app(odds)),
            "decision:8002": TestClient(decision_api.create_app(decision)),
            "news:8003": TestClient(news_api.app), "service": odds}


def test_daily_flow_records_a_virtual_bet_and_writes_excel(clients, tmp_path):
    service = clients["service"]
    service.set_odds(MATCH.match_id, 2.0, 3.6, 3.9)
    trail, result = run_workflow(FLOWS / "daily_cron.json", "Jadwal harian 09.00", clients)
    assert trail == ["Jadwal harian 09.00", "Tunggu layanan siap", "Muat data liga", "Cek skor", "Target berita",
                     "Ada target berita?", "News Agent", "Simpan sinyal berita", "Kandidat", "Validasi sentimen",
                     "Keputusan", "Buat Excel"]
    bet, = service.account()["bets"]
    assert (bet["home"], bet["selection"], bet["status"]) == ("Real Madrid", "home", "pending")
    assert bet["stake"] == 200_000, "maksimum 2% dari bankroll"
    assert service.view(MATCH)["news_shift"] < 0, "sinyal berita ikut dihitung"
    assert result["picks"] == 1 and len(list((tmp_path / "data" / "picks").glob("*.xlsx"))) == 1

    # Dijalankan ulang dengan tombol pada hari yang sama: laga yang sama tidak dipasang dua kali.
    manual, _ = run_workflow(FLOWS / "daily_cron.json", "Jalankan sekarang", clients)
    assert manual[1:] == trail[2:], "sama, tanpa menunggu"
    assert len(service.account()["bets"]) == 1


def test_bad_news_stops_the_bet_at_the_last_step(clients, monkeypatch):
    service = clients["service"]
    service.set_odds(MATCH.match_id, 2.0, 3.6, 3.9)
    monkeypatch.setattr(FakeHarness, "sentiment", (-1.2, 0.4))
    run_workflow(FLOWS / "daily_cron.json", "Jadwal harian 09.00", clients)
    account = service.account()
    assert account["bets"] == [] and account["summary"]["vetoed"]["n_bets"] == 1
    view = service.view(MATCH)
    assert view["sentiment"]["home"] == -1.2 and view["evaluation"]["action"] == "skip"
    assert "Real Madrid -1.2, Elche +0.4" in view["evaluation"]["alasan"]


def test_bets_continue_when_the_sentiment_step_fails(clients):
    clients["service"].set_odds(MATCH.match_id, 2.0, 3.6, 3.9)
    trail, _ = run_workflow(FLOWS / "daily_cron.json", "Jadwal harian 09.00",
                            {**clients, "odds:8001": BrokenSentiment(clients["odds:8001"])})
    assert "Validasi sentimen" in trail
    bet, = clients["service"].account()["bets"]
    assert "belum dicek" in bet["alasan"]


def test_daily_command_places_the_same_bet_without_n8n(clients, tmp_path, monkeypatch):
    """`python -m edge_sim daily` (timer biasa) dan workflow n8n harus memberi keputusan yang sama."""
    clients["service"].set_odds(MATCH.match_id, 2.0, 3.6, 3.9)
    run_workflow(FLOWS / "daily_cron.json", "Jadwal harian 09.00", clients)

    plain = make_service(tmp_path / "timer", monkeypatch, [NOW])
    plain.history.save(LeagueData(league="LALIGA", matches=[*history(), MATCH]))
    plain.history.sleep = lambda seconds: None
    plain._harness = FakeHarness()
    plain.set_odds(MATCH.match_id, 2.0, 3.6, 3.9)
    assert _daily(plain, 1)["news"]["signals"] == 1

    keys = ("match_id", "selection", "odds", "p_model", "edge", "stake", "status")
    (by_n8n,), (by_timer,) = clients["service"].account()["bets"], plain.account()["bets"]
    assert {k: by_timer[k] for k in keys} == {k: by_n8n[k] for k in keys}


def test_daily_flow_without_odds_skips_news_and_places_nothing(clients):
    trail, result = run_workflow(FLOWS / "daily_cron.json", "Jadwal harian 09.00", clients)
    assert "News Agent" not in trail, "tanpa odds tidak ada token yang dipakai"
    assert trail[-4:] == ["Kandidat", "Validasi sentimen", "Keputusan", "Buat Excel"]
    assert result["picks"] == 0 and result["odds_needed"] == 1
    assert clients["service"].account()["bets"] == []


def test_webhook_flow_returns_the_excel_file(clients):
    clients["service"].set_odds(MATCH.match_id, 2.0, 3.6, 3.9)
    trail, result = run_workflow(FLOWS / "manual_webhook.json", "Webhook", clients)
    assert trail[0] == "Webhook" and trail[-2:] == ["Unduh Excel", "Kirim Excel"]
    assert result["file"][:2] == b"PK"
    assert len(clients["service"].account()["bets"]) == 1


def test_closing_flow_is_harmless_without_an_odds_provider(clients):
    trail, result = run_workflow(FLOWS / "daily_cron.json", "Setiap 30 menit", clients)
    assert trail == ["Setiap 30 menit", "Closing odds"] and result == {"captured": 0, "errors": []}
