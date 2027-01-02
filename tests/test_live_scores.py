"""Skor langsung: hanya tampilan, hemat permintaan, dan perkiraan menitnya masuk akal."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from audit_helpers import NOW, cand, make_service
from edge_sim.common.schemas import Sport
from edge_sim.data_sources.history import SPORTSDB_GATE, LeagueData, make_match
from edge_sim.data_sources.http import SourceError
from edge_sim.data_sources.live_scores import soccer_clock

KICKOFF = NOW + timedelta(hours=1)


class Reply:
    def __init__(self, data):
        self.text, self.headers = json.dumps(data), {}


class Web:
    """Jaringan tiruan: jawaban per potongan URL, dan catatan permintaannya."""

    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, **kwargs):
        name = next(key for key in self.answers if key in url)
        self.calls.append(name)
        answer = self.answers[name]
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer)


def sportsdb(status, home=None, away=None, teams=("Rayo Vallecano", "Atlético Madrid")):
    return {"events": [{"strTimestamp": KICKOFF.strftime("%Y-%m-%dT%H:%M:%S"), "dateEvent": f"{KICKOFF:%Y-%m-%d}",
                        "strHomeTeam": teams[0], "strAwayTeam": teams[1], "strStatus": status, "intRound": "3",
                        "intHomeScore": home, "intAwayScore": away}]}


def start(tmp_path, monkeypatch, web, *, league="LALIGA", sport=Sport.SOCCER,
          teams=("Rayo Vallecano", "Atletico Madrid"), selection="home"):
    """Layanan dengan satu taruhan Rp100.000 @ 4,8 yang laganya sudah berjalan `clock` menit."""
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    match = make_match(league, sport, KICKOFF, *teams)
    service.history.save(LeagueData(league=league, matches=[match]))
    bet = cand(match.match_id, match.home_team, match.away_team, match.kickoff, league=league, sport=sport, p=0.25, odds=4.8)
    decision, = service.decide([bet.model_copy(update={"selection": selection})])
    assert decision.action == "bet"
    if league == "LALIGA":
        cache = service.history.folder / "cache" / "LALIGA-2026-2027.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"3": {"at": NOW.isoformat(), **sportsdb("NS")}}), encoding="utf-8")
    service.history.fetch = web

    def at(minutes):
        clock[0] = KICKOFF + timedelta(minutes=minutes)
        return service.live()

    return service, at, decision.stake


@pytest.mark.parametrize("phase, minute, elapsed, expected", [
    ("first_half", None, 0, ("first_half", 1)),
    ("first_half", None, 47, ("first_half", 45)),
    ("first_half", 20, 30, ("first_half", 20)),  # menit resmi mengalahkan jam kickoff
    ("half_time", 45, 50, ("half_time", None)),
    ("second_half", None, 63, ("second_half", 46)),
    ("second_half", None, 60, ("second_half", 46)),
    ("second_half", 78, 99, ("second_half", 78)),
    ("second_half", None, 125, ("second_half", 90)),  # waktu tambahan
    ("playing", None, 10, ("first_half", 11)),
    ("playing", None, 55, ("half_time", None)),
    ("playing", None, 70, ("second_half", 53)),
    ("extra_time", None, 120, ("extra_time", None)),
    ("finished", 90, 118, ("finished", None)),
])
def test_soccer_clock(phase, minute, elapsed, expected):
    assert soccer_clock(phase, minute, elapsed) == expected


def test_live_score_comes_from_the_round_and_never_settles_the_bet(tmp_path, monkeypatch):
    web = Web(eventsround=sportsdb("2H", "1", "2"))
    service, at, stake = start(tmp_path, monkeypatch, web)
    before = service.account()
    assert at(-5)["bets"] == [] and web.calls == [], "belum mulai: tidak ada yang perlu ditanya"
    row, = at(99)["bets"]
    assert (row["home_score"], row["away_score"], row["phase"], row["minute"]) == (1, 2, "second_half", 82)
    assert not row["minute_official"] and row["source"] == "TheSportsDB"
    assert row["winning"] is False and row["pnl_if_now"] == -stake
    web.answers["eventsround"] = sportsdb("FT", "3", "2")
    row, = at(116)["bets"]
    assert row["phase"] == "finished" and row["winning"] and row["pnl_if_now"] == pytest.approx(stake * 3.8)
    after = service.account()
    assert after["bets"] == before["bets"] and after["bankroll"] == before["bankroll"], "hanya tampilan"


def test_requests_are_shared_and_cached_for_a_minute(tmp_path, monkeypatch):
    web = Web(eventsround=sportsdb("1H", "0", "0"))
    _, at, _ = start(tmp_path, monkeypatch, web)
    at(10), at(10.5), at(10.9)
    assert len(web.calls) == 1
    at(11.1)
    assert len(web.calls) == 2
    at(60 * 4 + 1)
    assert len(web.calls) == 2, "laga yang sudah lama lewat tidak ditanya lagi"


def test_failures_keep_the_last_score_and_wait_when_blocked(tmp_path, monkeypatch):
    web = Web(eventsround=sportsdb("1H", "1", "0"))
    _, at, _ = start(tmp_path, monkeypatch, web)
    at(10)
    web.answers["eventsround"] = SourceError("HTTP 429 dari www.thesportsdb.com")
    result = at(12)
    assert result["bets"][0]["home_score"] == 1 and "HTTP 429" in result["errors"][0]
    at(13)
    assert len(web.calls) == 2, "diblokir: menunggu dua menit, bukan mencoba terus"
    web.answers["eventsround"] = {"events": [{"strHomeTeam": None}, "rusak"]}
    assert "format datanya berubah" in at(15)["errors"][0]
    web.answers["eventsround"] = sportsdb("1H", "2", "0")
    result = at(17)
    assert result["errors"] == [] and result["bets"][0]["home_score"] == 2


def test_live_score_waits_for_a_running_league_download(tmp_path, monkeypatch):
    """Batas TheSportsDB berlaku untuk semuanya, jadi skor langsung tidak menyela pemuatan data liga."""
    web = Web(eventsround=sportsdb("1H", "1", "0"))
    _, at, _ = start(tmp_path, monkeypatch, web)
    with SPORTSDB_GATE:
        result = at(10)
    assert web.calls == [] and "pemuatan data liga" in result["errors"][0]
    assert result["bets"][0]["phase"] == "first_half" and result["bets"][0]["home_score"] is None


def test_without_any_live_source_the_minute_is_estimated_until_the_match_should_be_over(tmp_path, monkeypatch):
    service, at, _ = start(tmp_path, monkeypatch, Web())
    (service.history.folder / "cache" / "LALIGA-2026-2027.json").unlink()  # rondenya tidak diketahui
    row, = at(70)["bets"]
    assert (row["phase"], row["minute"], row["source"]) == ("second_half", 53, None)
    assert row["winning"] is None and row["home_score"] is None
    row, = at(140)["bets"]
    assert (row["phase"], row["minute"]) == ("ended", None)


def test_extra_time_score_does_not_judge_a_ninety_minute_bet(tmp_path, monkeypatch):
    web = Web(eventsround=sportsdb("ET", "2", "1"))
    _, at, _ = start(tmp_path, monkeypatch, web)
    row, = at(125)["bets"]
    assert row["phase"] == "extra_time" and row["home_score"] == 2 and row["winning"] is None
    web.answers["eventsround"] = sportsdb("AET", "2", "1")
    assert at(150)["bets"][0]["winning"] is None


def fpl(minutes, home, away, *, started=True, done=False):
    return [{"kickoff_time": KICKOFF.strftime("%Y-%m-%dT%H:%M:%SZ"), "team_h": 1, "team_a": 2, "started": started,
             "finished": False, "finished_provisional": done, "minutes": minutes,
             "team_h_score": home, "team_a_score": away}]


def test_epl_uses_the_official_minute(tmp_path, monkeypatch):
    boot = {"teams": [{"id": 1, "name": "Nott'm Forest"}, {"id": 2, "name": "Fulham"}],
            "events": [{"id": 18, "is_current": False}, {"id": 19, "is_current": True}]}
    web = Web(bootstrap=boot, fixtures=fpl(0, None, None, started=False))
    _, at, _ = start(tmp_path, monkeypatch, web, league="EPL", teams=("Nottingham Forest", "Fulham"), selection="draw")
    row, = at(2)["bets"]
    assert row["phase"] == "scheduled" and row["minute"] is None, "kickoff mundur: jangan menebak menit"
    for minutes, elapsed, phase in ((30, 35, "first_half"), (45, 47, "first_half"), (45, 55, "half_time"), (67, 85, "second_half")):
        web.answers["fixtures"] = fpl(minutes, 1, 1)
        row, = at(elapsed)["bets"]
        assert (row["phase"], row["winning"]) == (phase, True)
    assert row["minute"] == 67 and row["minute_official"]
    web.answers["fixtures"] = fpl(90, 2, 1, done=True)
    assert at(116)["bets"][0]["phase"] == "finished"
    assert web.calls.count("bootstrap") == 2, "nama tim dan gameweek cukup sekali per jam"


def test_nba_shows_the_quarter(tmp_path, monkeypatch):
    monkeypatch.setenv("BALLDONTLIE_API_KEY", "kunci-uji")
    game = {"datetime": KICKOFF.strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "3rd Qtr", "status_state": "in_progress",
            "period": 3, "time": "Q3 5:32", "home_team": {"full_name": "Boston Celtics"},
            "visitor_team": {"full_name": "Miami Heat"}, "home_team_score": 70, "visitor_team_score": 70}
    web = Web(balldontlie={"data": [game]})
    _, at, _ = start(tmp_path, monkeypatch, web, league="NBA", sport=Sport.BASKETBALL, teams=("Boston Celtics", "Miami Heat"))
    row, = at(80)["bets"]
    assert (row["phase"], row["period"], row["minute"]) == ("playing", 3, None)
    assert row["winning"] is None, "basket tidak bisa berakhir seri"
    game.update(status="Halftime", period=2, time="Half", home_team_score=61)
    assert at(82)["bets"][0]["phase"] == "half_time"
    game.update(status="Final", status_state="final", period=4, time="Final", home_team_score=101)
    row, = at(150)["bets"]
    assert row["phase"] == "finished" and row["winning"]


def test_scores_api_credits_are_only_spent_once_the_match_should_be_over(tmp_path, monkeypatch):
    service, at, _ = start(tmp_path, monkeypatch, Web(eventsround=sportsdb("2H", "1", "2")))
    asked = []
    monkeypatch.setattr(service, "_api_scores", lambda league, errors: asked.append(league) or [])
    monkeypatch.setattr(service.history, "refresh", lambda league, strength: service.history.load(league))
    at(80)
    assert service.check_scores()["still_pending"] == 1 and asked == []
    at(140)
    service.check_scores()
    assert asked == ["LALIGA"]
