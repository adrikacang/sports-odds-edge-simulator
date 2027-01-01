"""Sumber riwayat EPL: openfootball (CC0) untuk musim lalu, API FPL untuk musim berjalan."""

from __future__ import annotations

import json

from audit_helpers import NOW, make_settings
from edge_sim.data_sources.history import HistoryStore


class Reply:
    def __init__(self, text):
        self.text = text


def test_epl_uses_openfootball_for_past_seasons_and_fpl_for_current(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, monkeypatch)
    settings.leagues["EPL"].history_seasons = [2025, 2026]
    urls = []

    def fetch(url, **kwargs):
        urls.append(url)
        if "openfootball" in url:
            return Reply(json.dumps({"matches": [
                {"date": "2025-08-16", "time": "12:30", "team1": "Aston Villa FC", "team2": "Newcastle United FC",
                 "score": [0, 0]},  # openfootball menulis 0-0 sebagai daftar
                {"date": "2025-08-15", "time": "20:00", "team1": "Liverpool FC", "team2": "AFC Bournemouth",
                 "score": {"ft": [4, 2], "ht": [1, 0]}}]}))
        if "bootstrap" in url:
            return Reply(json.dumps({"teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Chelsea"}]}))
        return Reply(json.dumps([{"kickoff_time": "2026-09-12T14:00:00Z", "team_h": 1, "team_a": 2,
                                  "finished": False}]))

    store = HistoryStore(settings, fetch=fetch, now=lambda: NOW, sleep=lambda s: None)
    data = store.refresh("EPL")
    assert sorted((m.home_team, m.home_score, m.away_score) for m in data.matches) == [
        ("Arsenal", None, None), ("Aston Villa", 0, 0), ("Liverpool", 4, 2)]
    assert not any("football-datasets" in url for url in urls)
    assert sum("2025-26" in url for url in urls) == 1

    store.refresh("EPL")  # musim selesai yang lengkap diambil dari cache
    assert sum("2025-26" in url for url in urls) == 1
