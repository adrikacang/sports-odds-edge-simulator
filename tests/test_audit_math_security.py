"""Regresi audit: perbandingan Brier, odds tak hingga, Host News API, dan penyaring pemain."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from audit_helpers import NOW, make_service, make_settings
from edge_sim.backtest.engine import BacktestResult, PredictionRecord
from edge_sim.common.schemas import Sport
from edge_sim.data_sources.history import LeagueData, make_match
from edge_sim.evaluation.metrics import summarize


def test_brier_model_vs_closing_compares_the_same_matches():
    good = {"home": 0.8, "away": 0.2}
    bad = {"home": 0.1, "away": 0.9}
    result = BacktestResult(initial_bankroll=100.0, final_bankroll=100.0, equity=[(NOW, 100.0)])
    result.predictions = [
        PredictionRecord("1", "NBA", NOW, "home", good, good, good, good),  # model == closing
        PredictionRecord("2", "NBA", NOW, "home", bad, bad, bad, None),     # tanpa closing
    ]
    assert "closing line (Brier lebih tinggi)" not in summarize(result)["verdict"]["detail"]


def test_infinite_odds_are_rejected(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    match = make_match("NBA", Sport.BASKETBALL, NOW + timedelta(hours=5), "Los Angeles Lakers", "Boston Celtics")
    service.history.save(LeagueData(league="NBA", matches=[match]))
    with pytest.raises(ValueError):
        service.set_odds(match.match_id, float("inf"), None, 1.01)
    # Sekarang odds sudah disimpan SEBELUM error, sehingga seluruh halaman liga ikut gagal.
    assert service.ledger.latest_odds(match.match_id) is None
    service.upcoming("NBA")


def test_news_api_rejects_foreign_host(tmp_path, monkeypatch):
    from edge_sim.news import api

    settings = make_settings(tmp_path, monkeypatch)
    settings.news.provider = "none"
    api.app.dependency_overrides[api.get_harness] = lambda: SimpleNamespace(settings=settings)
    try:
        response = TestClient(api.app).get("/health", headers={"host": "attacker.example"})
    finally:
        api.app.dependency_overrides.clear()
    assert response.status_code == 400


def test_llm_player_names_must_match_whole_words(tmp_path, monkeypatch):
    from edge_sim.news.harness import NewsHarness, _Run
    from edge_sim.news.llm import Verdict

    settings = make_settings(tmp_path, monkeypatch)
    settings.news.provider = "none"
    harness = NewsHarness(settings, cache_dir=tmp_path / "cache", now=lambda: NOW)
    match = make_match("EPL", Sport.SOCCER, NOW + timedelta(days=1), "Arsenal", "Chelsea")
    run = _Run(False)
    verdict = Verdict(absent_players=["Son"], impact=-1, confidence=0.5)
    harness._add_llm_signal(run, match, "Arsenal", "Arsenal injury news this season", [], verdict)
    assert run.result.signals[0].absent_players == []


def test_monte_carlo_counts_days_where_stop_loss_triggered(tmp_path, monkeypatch):
    from edge_sim.evaluation.montecarlo import run_risk_simulation

    risk = make_settings(tmp_path, monkeypatch).risk
    # 3 taruhan 2% kalah = -6% sehari, di atas stop-loss 5%.
    result = run_risk_simulation(risk, initial_bankroll=10_000_000, odds=2.0, p_model=0.6, p_true=0.001, n_bets=30, bets_per_day=3, paths=100)
    assert result["stop_loss_days_mean"] > 0
