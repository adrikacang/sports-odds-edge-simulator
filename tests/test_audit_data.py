"""Regresi audit: integritas jadwal, riwayat, dan penyelesaian taruhan. Tanpa jaringan."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

from audit_helpers import NOW, cand, make_service, make_settings
from edge_sim.common.schemas import Sport
from edge_sim.common.teams import slug
from edge_sim.data_sources.history import HistoryStore, LeagueData, make_match, merge_matches
from edge_sim.data_sources.http import Reply

LAL, BOS = "Los Angeles Lakers", "Boston Celtics"


def test_nba_back_to_back_games_are_not_merged():
    first = make_match("NBA", Sport.BASKETBALL, NOW, LAL, BOS, 110, 90)
    second = make_match("NBA", Sport.BASKETBALL, NOW + timedelta(hours=24), LAL, BOS)
    merged = merge_matches([first, second])
    assert len(merged) == 2
    assert not merged[-1].finished, "laga ke-2 mewarisi skor laga ke-1"


def test_bet_is_not_settled_with_previous_days_score(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    first = make_match("NBA", Sport.BASKETBALL, NOW - timedelta(hours=20), LAL, BOS, 110, 90)
    second_kickoff = NOW + timedelta(hours=4)
    service.history.save(LeagueData(league="NBA", matches=[first]))
    service.decide([cand("NBA:g2", LAL, BOS, second_kickoff, league="NBA", sport=Sport.BASKETBALL)])

    clock[0] = second_kickoff + timedelta(minutes=10)  # laga ke-2 baru mulai
    assert service.check_scores()["settled"] == []


def test_rescheduled_fixture_leaves_no_ghost(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, monkeypatch)
    cfg = settings.leagues["EPL"]
    cfg.openfootball = None
    kickoff = [NOW + timedelta(days=5)]

    def fetch(url, **kwargs):
        if "bootstrap" in url:
            return Reply(json.dumps({"teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Chelsea"}]}))
        return Reply(json.dumps([{"kickoff_time": kickoff[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  "team_h": 1, "team_a": 2, "finished": False}]))

    store = HistoryStore(settings, fetch=fetch, now=lambda: NOW, sleep=lambda s: None)
    store.refresh("EPL")
    kickoff[0] += timedelta(hours=53)  # jadwal TV: Sabtu -> Senin malam
    data = store.refresh("EPL")
    assert [m.kickoff for m in data.matches] == [kickoff[0]]


def test_result_recorded_during_refresh_is_not_lost(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, monkeypatch)
    cfg = settings.leagues["EPL"]
    cfg.fpl = False
    cfg.thesportsdb_id = None
    cfg.history_seasons = [2026]
    manual = make_match("EPL", Sport.SOCCER, NOW - timedelta(days=2), "Arsenal", "Chelsea", 2, 1)
    store: HistoryStore

    def fetch(url, **kwargs):  # pengguna memasukkan skor saat unduhan masih berjalan
        store.record_result(manual)
        return Reply(json.dumps({"matches": [
            {"date": "2026-08-20", "time": "15:00", "team1": "Leeds United FC", "team2": "Everton FC",
             "score": {"ft": [1, 0]}}]}))

    store = HistoryStore(settings, fetch=fetch, now=lambda: NOW, sleep=lambda s: None)
    data = store.refresh("EPL")
    assert any(m.home_team == "Arsenal" and m.finished for m in data.matches)


def test_balldontlie_incremental_window_has_no_gap(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, monkeypatch)
    monkeypatch.setenv("BALLDONTLIE_API_KEY", "dummy")
    settings.leagues["NBA"].history_seasons = [2026]
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    last_known = now - timedelta(days=40)  # aplikasi tidak dibuka 40 hari
    seen: list[dict] = []

    def fetch(url, **kwargs):
        seen.append(dict(kwargs["params"]))
        return Reply(json.dumps({"data": [], "meta": {}}))

    store = HistoryStore(settings, fetch=fetch, now=lambda: now, sleep=lambda s: None)
    store.save(LeagueData(league="NBA", matches=[
        make_match("NBA", Sport.BASKETBALL, last_known, LAL, BOS, 100, 90)]))
    store.refresh("NBA")
    start = seen[0].get("start_date")
    assert start is None or start <= last_known.date().isoformat()


def test_nba_home_games_on_consecutive_days_keep_separate_ids():
    """Miami-Chicago 31 Januari (20.00) dan 1 Februari 2026 (18.00 waktu New York): tanggal UTC-nya sama."""
    first, second = (datetime(2026, 2, 1, hour, tzinfo=timezone.utc) for hour in (1, 23))
    ids = [make_match("NBA", Sport.BASKETBALL, t, "Miami Heat", "Chicago Bulls").match_id for t in (first, second)]
    assert ids == ["NBA:20260131:miami-heat-vs-chicago-bulls", "NBA:20260201:miami-heat-vs-chicago-bulls"]
    late = make_match("NBA", Sport.BASKETBALL, first + timedelta(minutes=10), "Miami Heat", "Chicago Bulls")
    assert late.match_id == ids[0], "jam di penyedia odds biasanya 10 menit lebih lambat"


def test_ampersand_spelling_maps_to_same_model_team():
    from edge_sim.common.teams import canonical_team

    # openfootball menulis "&"; FPL/dataset menulis "Brighton". Model memakai string nama sebagai kunci.
    assert canonical_team("Brighton & Hove Albion FC") == canonical_team("Brighton")
    assert slug("Brighton & Hove Albion FC") == slug("Brighton")


def test_nba_spurs_is_not_renamed_to_tottenham():
    match = make_match("NBA", Sport.BASKETBALL, NOW, "Spurs", "Lakers")
    assert match.home_team != "Tottenham Hotspur"


def test_control_character_in_team_name_does_not_break_excel_export(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    service.decide([cand("EPL:20260902:a-vs-b", "A\x07", "B", NOW + timedelta(days=1))])
    service.export_picks(io.BytesIO(), record=False)  # sekarang: openpyxl IllegalCharacterError

