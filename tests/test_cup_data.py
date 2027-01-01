"""Data piala Eropa: skor dihitung sampai menit ke-90 (pasar 1X2), yang lolos dicatat terpisah."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from audit_helpers import NOW, make_settings
from edge_sim.common.schemas import Sport
from edge_sim.common.teams import canonical_team
from edge_sim.data_sources.history import (
    HistoryStore, fixture_key, make_match, parse_cup_score, parse_cup_text, regulation_score,
)
from edge_sim.data_sources.http import SourceError
from test_history_sources import Reply, event

CUP_TEXT = """= UEFA Champions League 2025/26

# Date       Tue Sep 16 2025 - Sat May 30 2026 (256d)

\u25aa League, Matchday 1
  Tue Sep 16 2025
    18:45  PSV (NED)               v Royale Union Saint-Gilloise (BEL)  1-3 (0-2)
           PAE Olympiakos SFP (GRE) v Paphos FC (CYP)          0-0
\u25aa League, Matchday 7
  Tue Jan 20
    21:00  FC Internazionale Milano (ITA) v Arsenal FC (ENG)         1-3 (1-2)
\u25aa Finals, Round of 16
  Tue Mar 17
    18:45  Sporting Clube de Portugal (POR) v FK Bod\u00f8/Glimt (NOR)      5-0 a.e.t. (3-0, 1-0)
\u25aa Finals, Final
  Sat May 30
    18:00  Paris Saint-Germain FC (FRA) v Arsenal FC (ENG)         4-3 pen. 1-1 a.e.t. (1-1, 0-1)
"""


@pytest.mark.parametrize("text,expected", [
    ("2-1 (1-1)", (2, 1, None)), ("0-0", (0, 0, None)), ("", (None, None, None)),
    ("5-0 a.e.t. (3-0, 1-0)", (3, 0, "home")), ("3-2 a.e.t. (3-0, 1-0)", (3, 0, "away")),
    ("4-3 pen. 1-1 a.e.t. (1-1, 0-1)", (1, 1, "home")), ("2-4 pen. 1-0 a.e.t. (1-0, 1-0)", (1, 0, "away")),
])
def test_score_is_taken_after_ninety_minutes(text, expected):
    assert parse_cup_score(text) == expected


def test_openfootball_cup_file(tmp_path):
    matches, countries, bad = parse_cup_text(CUP_TEXT, "UCL", ZoneInfo("Europe/Paris"))
    assert bad == 0
    assert [(m.home_team, m.home_score, m.away_score, m.winner, m.neutral) for m in matches] == [
        ("PSV Eindhoven", 1, 3, None, False), ("Olympiacos", 0, 0, None, False), ("Inter Milan", 1, 3, None, False),
        ("Sporting CP", 3, 0, "home", False), ("Paris Saint-Germain", 1, 1, "home", True)]
    # Baris tanpa jam memakai jam di atasnya; tahun berganti setelah Desember.
    assert matches[1].kickoff == datetime(2025, 9, 16, 16, 45, tzinfo=timezone.utc)
    assert matches[2].kickoff == datetime(2026, 1, 20, 20, 0, tzinfo=timezone.utc)
    assert countries["Union Saint-Gilloise"] == "BEL" and countries["Bod\u00f8/Glimt"] == "NOR"


@pytest.mark.parametrize("full,first_leg,expected", [
    ((3, 2), (5, 2), (3, 0)),  # Juventus v Galatasaray 2026: 3-0 pada menit ke-90, lalu 3-2
    ((5, 0), (3, 0), (3, 0)),  # Sporting v Bodo/Glimt 2026
    ((1, 1), None, (1, 1)),    # final: imbang pada menit ke-90
    ((2, 1), None, (1, 1)),
    ((0, 1), (2, 0), None),    # mustahil menurut aturan agregat
])
def test_ninety_minute_score_follows_from_the_first_leg(full, first_leg, expected):
    assert regulation_score(full, first_leg) == expected


def test_same_pair_may_meet_again_in_the_knockout_phase():
    """Real Madrid v Man City dimainkan dua kali pada 2025/26: Desember (fase liga) dan Maret (16 besar)."""
    league, knockout = (make_match("UCL", Sport.SOCCER, datetime(year, month, 10, 20, tzinfo=timezone.utc),
                                   "Real Madrid", "Manchester City") for year, month in ((2025, 12), (2026, 3)))
    assert fixture_key(league, cup=True) != fixture_key(knockout, cup=True)
    assert fixture_key(league) == fixture_key(knockout), "di liga biasa pasangan ini hanya sekali per musim"


def cup_store(tmp_path, monkeypatch, sportsdb, now, past=None):
    """UCL tanpa liga pendukung: `past` = berkas openfootball musim lalu, `sportsdb(ronde)` = musim berjalan."""
    settings = make_settings(tmp_path, monkeypatch)
    settings.leagues["UCL"].strength_leagues = []
    settings.leagues["UCL"].history_seasons = [2025, 2026]
    rounds = []

    def fetch(url, **kwargs):
        if "openfootball" in url:
            if past and "2025-26/cl.txt" in url:
                return Reply(past)
            raise SourceError("HTTP 404 dari contoh")
        if kwargs["params"]["s"] != "2026-2027":
            return Reply("{}")
        rounds.append(kwargs["params"]["r"])
        return Reply(json.dumps({"events": sportsdb(kwargs["params"]["r"])}))

    return HistoryStore(settings, fetch=fetch, now=lambda: now, sleep=lambda s: None), rounds


def test_knockout_result_from_sportsdb_is_converted_to_ninety_minutes(tmp_path, monkeypatch):
    def rounds(number):
        return {
            32: [event("2027-02-16", "20:00:00", "Galatasaray", "Como", "5", "2", "FT"),
                 event("2027-02-24", "20:00:00", "Como", "Galatasaray", "3", "2", "AET")],
            16: [{**event("2027-03-09", "20:00:00", "Lille", "Porto", "1", "0", "FT"), "strCountry": "France"},
                 {**event("2027-03-17", "20:00:00", "Porto", "Lille", "1", "0", "AP"), "strCountry": "Portugal",
                  "intHomeScoreExtra": "3", "intAwayScoreExtra": "4"}],
            200: [{**event("2027-06-05", "19:00:00", "Real Madrid", "Arsenal", "2", "1", "AET"), "intRound": "200"}],
        }.get(number)

    store, asked = cup_store(tmp_path, monkeypatch, rounds, datetime(2027, 6, 6, 8, tzinfo=timezone.utc))
    data = store.refresh("UCL")
    found = {(m.home_team, m.away_team): (m.home_score, m.away_score, m.winner, m.neutral) for m in data.matches}
    assert found[("Como", "Galatasaray")] == (3, 0, "away", False)
    assert found[("Porto", "Lille")] == (1, 0, "away", False)  # kalah adu penalti
    assert found[("Real Madrid", "Arsenal")] == (1, 1, "home", True)
    assert data.countries == {"Lille": "FRA", "Porto": "POR"}
    assert asked == [*range(1, 9), 32, 16, 125, 150, 200]


def test_knockout_rounds_are_only_requested_once_they_can_exist(tmp_path, monkeypatch):
    store, asked = cup_store(tmp_path, monkeypatch, lambda number: [], NOW, past=CUP_TEXT)
    data = store.refresh("UCL")
    assert asked == list(range(1, 9))  # September: belum ada undian babak gugur
    assert len(data.matches) == 5 and data.countries["Inter Milan"] == "ITA"
    assert data.note is None, "berkas kualifikasi yang belum ada bukan masalah"


def test_supporting_leagues_are_refreshed_every_few_days(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, monkeypatch)
    settings.leagues["UCL"].strength_leagues = ["SERIEA"]
    settings.leagues["UCL"].history_seasons = settings.support_leagues["SERIEA"].history_seasons = [2026]
    clock, asked = [NOW], []

    def fetch(url, **kwargs):
        asked.append(kwargs["params"]["id"])
        return Reply(json.dumps({"events": [event("2026-08-22", "19:00:00", "Roma", "Lazio", "1", "0", "FT")]
                                 if kwargs["params"]["r"] == 1 else []}))

    store = HistoryStore(settings, fetch=fetch, now=lambda: clock[0], sleep=lambda s: None)
    store.refresh("UCL")
    assert 4332 in asked and store.load("SERIEA").matches[0].home_team == "Roma"
    for days, strength, expected in ((1, True, False), (4, False, False), (4, True, True)):
        clock[0] = NOW + timedelta(days=days)
        asked.clear()
        store.refresh("UCL", strength=strength)
        assert (4332 in asked) is expected, (days, strength)


@pytest.mark.parametrize("names", [
    # openfootball, TheSportsDB, The Odds API
    ("FC Internazionale Milano", "Inter Milan"), ("AS Roma", "Roma"), ("FC Bayern M\u00fcnchen", "Bayern Munich"),
    ("VfB Stuttgart", "Stuttgart"), ("Racing Club de Lens", "Lens", "RC Lens"), ("Lille OSC", "Lille"),
    ("Paris Saint-Germain FC", "Paris Saint-Germain", "Paris Saint Germain", "Paris SG"), ("Como 1907", "Como"),
    ("Sporting Clube de Portugal", "Sporting CP", "Sporting Lisbon"), ("FC Porto", "Porto"),
    ("PSV", "PSV Eindhoven"), ("Feyenoord Rotterdam", "Feyenoord"), ("Club Brugge KV", "Club Brugge"),
    ("Galatasaray SK", "Galatasaray"), ("Fenerbah\u00e7e", "Fenerbahce"), ("AEK Athen", "AEK Athens"),
    ("\u0160K Slovan Bratislava", "Slovan Bratislava"), ("SK Slavia Praha", "Slavia Prague", "Slavia Praha"),
    ("FK Bod\u00f8/Glimt", "Bod\u00f8/Glimt", "Bodo/Glimt"), ("Sabah FK", "Sabah Baku"), ("Viking FK", "Viking"),
    ("FK Shakhtar Donetsk", "Shakhtar Donetsk"), ("LASK", "LASK Linz"), ("SSC Napoli", "Napoli"),
])
def test_european_club_names_agree_across_sources(names):
    assert len({canonical_team(name) for name in names}) == 1


def test_similar_european_clubs_stay_distinct():
    clubs = ["AC Milan", "FC Internazionale Milano", "Sporting Clube de Portugal", "Sporting Clube de Braga",
             "Paris FC", "Paris Saint-Germain FC", "Viking FK", "V\u00edkingur", "V\u00edkingur Reykjav\u00edk", "FK Partizan",
             "FK Partizani", "Sparta Rotterdam", "AC Sparta Praha", "AEK Athen", "AEK Larnaca", "SK Slavia Praha",
             "FC Barcelona", "Dinamo Zagreb", "Dinamo Kiev", "Rangers FC", "Queens Park Rangers FC"]
    assert len({canonical_team(club) for club in clubs}) == len(clubs)
