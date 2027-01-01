"""Sumber riwayat sepak bola: openfootball (musim lalu), FPL dan TheSportsDB (musim berjalan)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from audit_helpers import NOW, make_settings
from edge_sim.common.schemas import Sport
from edge_sim.common.teams import canonical_team
from edge_sim.data_sources.history import HistoryStore, make_match, merge_matches
from edge_sim.data_sources.http import SourceError


class Reply:
    def __init__(self, text):
        self.text = text


def test_match_listed_twice_with_swapped_hosts_is_kept_once():
    """Kasus nyata di TheSportsDB (Super League 2025/26): satu laga tercatat sebagai A v B dan B v A."""
    def listed(day, home, away, *score):
        return make_match("ISL", Sport.SOCCER, datetime(*day, 12, tzinfo=timezone.utc), home, away, *score)

    august, february = (2025, 8, 22), (2026, 2, 7)
    merged = merge_matches([
        listed(august, "Persik Kediri", "Dewa United Banten", 3, 1),
        listed(august, "Dewa United Banten", "Persik Kediri", 3, 1),
        listed(february, "Dewa United Banten", "Persik Kediri"),
        listed(february, "Persik Kediri", "Dewa United Banten", 2, 1),
    ])
    assert [(m.home_team, m.home_score, m.away_score) for m in merged] == [
        ("Dewa United Banten", 3, 1), ("Persik Kediri", 2, 1)]
    legs = [listed((2026, 3, 1), "Persija", "Persib", 1, 0), listed((2026, 3, 4), "Persib", "Persija", 2, 2)]
    assert merge_matches(legs) == legs, "dua leg di hari berbeda tetap dua laga"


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


def event(day, clock, home, away, home_score=None, away_score=None, status="NS", postponed="no"):
    return {"strTimestamp": f"{day}T{clock}", "dateEvent": day, "strHomeTeam": home, "strAwayTeam": away,
            "intHomeScore": home_score, "intAwayScore": away_score, "strStatus": status, "strPostponed": postponed}


def la_liga_store(tmp_path, monkeypatch, sportsdb, current_openfootball=(), now=NOW):
    """La Liga dengan satu musim lalu (openfootball) dan musim berjalan dari `sportsdb(ronde)`."""
    settings = make_settings(tmp_path, monkeypatch)
    settings.leagues["LALIGA"].history_seasons = [2025, 2026]
    urls = []

    def fetch(url, **kwargs):
        urls.append(url)
        if "2025-26" in url:
            return Reply(json.dumps({"matches": [
                {"date": "2025-08-15", "time": "21:30", "team1": "Club Atlético de Madrid", "team2": "RCD Mallorca",
                 "score": {"ft": [2, 1]}}]}))
        if "openfootball" in url:
            return Reply(json.dumps({"matches": list(current_openfootball)}))
        return Reply(json.dumps({"events": sportsdb(kwargs["params"]["r"])}))

    return HistoryStore(settings, fetch=fetch, now=lambda: now, sleep=lambda s: None), urls


def test_current_season_comes_from_sportsdb_and_names_match_past_season(tmp_path, monkeypatch):
    rounds = {1: [event("2026-08-22", "19:00:00", "Atlético Madrid", "Real Betis", "1", "1", "FT")],
              2: [event("2026-09-05", "19:00:00", "Racing de Santander", "Atlético Madrid")]}
    store, urls = la_liga_store(tmp_path, monkeypatch, rounds.get)
    matches = store.refresh("LALIGA").matches
    assert [(m.home_team, m.away_team, m.home_score) for m in matches] == [
        ("Atlético Madrid", "Mallorca", 2), ("Atlético Madrid", "Real Betis", 1),
        ("Racing Santander", "Atlético Madrid", None)]
    assert not any("2026-27" in url for url in urls), "openfootball musim berjalan sering tertinggal"


def test_openfootball_uses_the_local_time_of_the_league(tmp_path, monkeypatch):
    store, _ = la_liga_store(tmp_path, monkeypatch, lambda number: [])
    first = store.refresh("LALIGA").matches[0]
    assert first.kickoff == datetime(2025, 8, 15, 19, 30, tzinfo=timezone.utc)  # 21.30 di Madrid


def test_fallback_ignores_fixtures_without_kickoff_time(tmp_path, monkeypatch):
    """Jam tebakan bisa membuat laga yang sudah mulai tampak belum mulai."""
    def down(number):
        raise SourceError("TheSportsDB mati")

    current = [
        {"date": "2026-08-23", "time": "21:00", "team1": "Sevilla FC", "team2": "Getafe CF", "score": {"ft": [1, 0]}},
        {"date": "2026-09-06", "team1": "Levante UD", "team2": "Valencia CF"},
        {"date": "2026-09-06", "time": "21:00", "team1": "Villarreal CF", "team2": "Elche CF"}]
    store, _ = la_liga_store(tmp_path, monkeypatch, down, current)
    data = store.refresh("LALIGA")
    assert [m.home_team for m in data.matches] == ["Atlético Madrid", "Sevilla", "Villarreal"]
    assert "TheSportsDB mati" in data.note


def test_rate_limit_waits_as_long_as_the_server_asks(tmp_path, monkeypatch):
    waits, replies = [], [SourceError("HTTP 429 dari contoh", retry_after=112), Reply("ok")]

    def fetch(url, **kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    store = HistoryStore(make_settings(tmp_path, monkeypatch), fetch=fetch, now=lambda: NOW, sleep=waits.append)
    errors: list[str] = []
    assert store._get("https://contoh", errors, pause=5) == "ok"
    assert waits == [5, 113] and errors == []


@pytest.mark.parametrize("days_ahead,age,stale", [
    (-1, timedelta(minutes=20), True),
    (5, timedelta(hours=11), False), (5, timedelta(hours=13), True),
    (20, timedelta(days=2), False), (20, timedelta(days=4), True),
    (60, timedelta(days=4), False), (60, timedelta(days=10), True),
])
def test_distant_rounds_are_rechecked_less_often(tmp_path, monkeypatch, days_ahead, age, stale):
    store, _ = la_liga_store(tmp_path, monkeypatch, lambda number: [])
    day = (NOW + timedelta(days=days_ahead)).date().isoformat()
    stored = {"at": (NOW - age).isoformat(), "events": [event(day, "19:00:00", "Getafe", "Elche")]}
    assert store._stale_round(stored, 30) is stale


def test_round_with_a_postponed_match_keeps_being_rechecked(tmp_path, monkeypatch):
    store, _ = la_liga_store(tmp_path, monkeypatch, lambda number: [])
    played = event("2026-08-01", "19:00:00", "Getafe", "Elche", "1", "0", "FT")
    waiting = event("2026-08-01", "19:00:00", "Sevilla", "Levante", status="PST", postponed="yes")
    for events, age, stale in [([played], 30, False), ([played, waiting], 2, False), ([played, waiting], 4, True)]:
        stored = {"at": (NOW - timedelta(days=age)).isoformat(), "events": events}
        assert store._stale_round(stored, 1) is stale


def test_postponed_match_disappears_until_it_has_a_new_date(tmp_path, monkeypatch):
    """Jadwal lama tidak boleh tetap tampil, sebab laga itu tidak dimainkan pada jam tersebut."""
    match = {"event": event("2026-09-12", "19:00:00", "Sevilla", "Levante")}
    store, _ = la_liga_store(tmp_path, monkeypatch, lambda number: [match["event"]] if number == 1 else [])

    def schedule():
        for cached in store.folder.glob("cache/*2026-2027.json"):
            cached.unlink()  # anggap ronde sudah waktunya dicek ulang
        return [m.kickoff.day for m in store.refresh("LALIGA").matches if not m.finished]

    assert schedule() == [12]
    match["event"] = event("2026-09-12", "19:00:00", "Sevilla", "Levante", status="PST", postponed="yes")
    assert schedule() == []
    assert store.load("LALIGA").postponed == [("sevilla", "levante", 2026)]
    match["event"] = event("2026-09-23", "19:00:00", "Sevilla", "Levante")
    assert schedule() == [23]
    assert store.load("LALIGA").postponed == []


def test_fpl_match_without_a_date_disappears(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, monkeypatch)
    settings.leagues["EPL"].history_seasons = [2026]
    fixture = {"kickoff_time": "2026-09-12T14:00:00Z", "team_h": 1, "team_a": 2, "finished": False}

    def fetch(url, **kwargs):
        if "bootstrap" in url:
            return Reply(json.dumps({"teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Chelsea"}]}))
        other = {"kickoff_time": "2026-09-13T14:00:00Z", "team_h": 2, "team_a": 1, "finished": False}
        return Reply(json.dumps([fixture, other]))

    store = HistoryStore(settings, fetch=fetch, now=lambda: NOW, sleep=lambda s: None)
    assert len(store.refresh("EPL").matches) == 2
    fixture["kickoff_time"] = None
    assert [m.home_team for m in store.refresh("EPL").matches] == ["Chelsea"]


@pytest.mark.parametrize("names", [
    # openfootball, TheSportsDB, variasi lain yang umum di sumber odds
    ("Athletic Club", "Athletic Bilbao"), ("CA Osasuna", "Osasuna"),
    ("Club Atlético de Madrid", "Atlético Madrid", "Atletico Madrid"), ("Deportivo Alavés", "Alavés", "Alaves"),
    ("RC Celta de Vigo", "Celta Vigo", "RC Celta"), ("RCD Espanyol de Barcelona", "Espanyol"),
    ("RC Deportivo La Coruña", "Deportivo de A Coruña", "Deportivo La Coruna"),
    ("Real Racing Club de Santander", "Racing de Santander", "Racing Santander"),
    ("Real Betis Balompié", "Real Betis"), ("Real Sociedad de Fútbol", "Real Sociedad"),
    ("Rayo Vallecano de Madrid", "Rayo Vallecano"), ("Málaga CF", "Málaga", "Malaga"),
    ("FC Barcelona", "Barcelona"), ("Levante UD", "Levante"), ("RCD Mallorca", "Mallorca"),
    ("UD Las Palmas", "Las Palmas"), ("CD Leganés", "Leganés", "Leganes"), ("Real Oviedo", "Oviedo"),
    ("Swansea City AFC", "Swansea City", "Swansea"), ("Wrexham AFC", "Wrexham"),
    ("Queens Park Rangers FC", "QPR"), ("West Bromwich Albion FC", "West Brom"),
])
def test_team_names_agree_across_sources(names):
    assert len({canonical_team(name) for name in names}) == 1


def test_similar_clubs_stay_distinct():
    clubs = ["FC Barcelona", "RCD Espanyol de Barcelona", "Real Madrid CF", "Club Atlético de Madrid", "Athletic Club",
             "Deportivo Alavés", "RC Deportivo La Coruña", "Real Sociedad de Fútbol", "Charlton Athletic FC"]
    assert len({canonical_team(club) for club in clubs}) == len(clubs)
