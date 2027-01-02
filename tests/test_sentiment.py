"""Validasi sentimen: hanya bisa menolak taruhan, dan hanya ditanyakan untuk laga yang sudah lolos saringan lain."""

from __future__ import annotations

from datetime import timedelta

import pytest

from audit_helpers import NOW, cand, make_service
from edge_sim.common.config import RiskCfg
from edge_sim.common.schemas import ManualPick, Sentiment, Sport
from edge_sim.data_sources.history import make_match
from edge_sim.decision.engine import DecisionEngine
from edge_sim.decision.risk import DayState
from helpers import START, candidate


def mood(home, away, match_id="M1", as_of=START):
    return Sentiment(match_id=match_id, home=home, away=away, sources=["https://contoh.test/a"], as_of=as_of)


def decide(options, max_gap=1.0):
    day = DayState(START.date(), 1_000_000)
    return DecisionEngine(RiskCfg(), max_gap).decide(options, day, 1_000_000, 1_000_000)[0]


# ---------- aturan di Decision API ----------
@pytest.mark.parametrize("selection, home, away, action", [
    ("home", -0.4, 0.6, "skip"),  # tepat di batas 1,0
    ("home", -0.3, 0.6, "bet"),
    ("home", 2.0, -2.0, "bet"),
    ("away", 0.6, -0.4, "skip"),
    ("away", -2.0, 2.0, "bet"),
])
def test_pick_is_refused_only_when_news_is_clearly_worse_for_it(selection, home, away, action):
    decision = decide([candidate(selection=selection, sentiment=mood(home, away))])
    assert decision.action == action
    assert (decision.reason_code == "sentiment") == (action == "skip")
    assert f"A {home:+.1f}, B {away:+.1f}" in decision.alasan


@pytest.mark.parametrize("home, away", [(2, -2), (-2, 2)])
def test_draw_picks_are_not_judged(home, away):
    """Seri tidak memihak tim mana pun."""
    decision = decide([candidate(selection="draw", p=0.30, odds=3.6, sentiment=mood(home, away))])
    assert decision.action == "bet" and "sentimen" not in decision.alasan


def test_good_news_never_raises_the_stake():
    plain, praised = decide([candidate()]), decide([candidate(sentiment=mood(2, -2))])
    same = {"alasan"}
    assert plain.model_dump(exclude=same) == praised.model_dump(exclude=same)
    assert "belum dicek" in plain.alasan


def test_rule_is_off_without_a_limit():
    """Backtest tidak punya sentimen historis, jadi hasilnya tidak boleh berubah."""
    decision = decide([candidate(sentiment=mood(-2, 2))], max_gap=None)
    assert decision.action == "bet" and "sentimen" not in decision.alasan


# ---------- laga mana yang ditanyakan ----------
class Agent:
    """Pengganti News Agent: nilai tetap per tuan rumah, dan catatan laga yang ditanyakan."""

    def __init__(self, service, **scores):
        self.now, self.scores, self.asked = service.now, scores, []
        service._harness = self

    def get_sentiment(self, match):
        self.asked.append(match.home_team)
        score = self.scores.get(match.home_team, (0, 0))
        if isinstance(score, Exception):
            raise score
        return mood(*score, match.match_id, self.now())


def game(home, hours=5, **extra):
    match = make_match("EPL", Sport.SOCCER, NOW + timedelta(hours=hours), home, "Chelsea")
    return cand(match.match_id, home, "Chelsea", match.kickoff, **extra)


def test_only_matches_that_pass_every_other_filter_are_asked(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    agent = Agent(service)
    service.decide([game("Burnley")])
    service.check_sentiment([game("Arsenal"), game("Burnley"), game("Leeds United", p=0.50),
                             game("Everton").model_copy(update={"confidence": 0.3}), game("Fulham", hours=-1),
                             game("Brentford").model_copy(update={"selection": "draw"})])
    assert agent.asked == ["Arsenal"], "yang lain: sudah dipasang, edge kecil, confidence rendah, sudah mulai, dan seri"


def test_answer_is_reused_until_it_is_old(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    agent = Agent(service, Arsenal=(-1, 1))
    assert service.check_sentiment([game("Arsenal", hours=20)])["checked"] == 1
    clock[0] += timedelta(hours=5)
    again = service.check_sentiment([game("Arsenal", hours=20)])
    assert again["checked"] == 0 and again["candidates"][0].sentiment.home == -1
    clock[0] += timedelta(hours=2)
    service.check_sentiment([game("Arsenal", hours=20)])
    assert agent.asked == ["Arsenal"] * 2


def test_a_refused_bet_frees_room_for_a_match_that_was_also_checked(tmp_path, monkeypatch):
    """Batas harian 6% cukup untuk tiga taruhan 2%."""
    service = make_service(tmp_path, monkeypatch, [NOW])
    Agent(service, Arsenal=(-1, 1))
    games = [game(team, hours) for hours, team in enumerate(("Arsenal", "Burnley", "Everton", "Fulham"), 1)]
    decisions = service.decide(service.check_sentiment(games)["candidates"])
    assert [d.reason_code for d in decisions] == ["sentiment", "ok", "ok", "ok"]
    assert not any("belum dicek" in d.alasan for d in decisions)


def test_failed_check_does_not_stop_the_bets_and_is_not_repeated(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    agent = Agent(service, Arsenal=TimeoutError("lambat"))
    result = service.check_sentiment([game("Arsenal", 1), game("Burnley", 2)])
    assert result["errors"] == ["sentimen berita tidak dicek: lambat"] and agent.asked == ["Arsenal"]
    decisions = service.decide(result["candidates"])
    assert [d.action for d in decisions] == ["bet", "bet"] and all("belum dicek" in d.alasan for d in decisions)


def test_switched_off_means_no_calls_and_no_notes(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    service.settings.sentiment.enabled, agent = False, Agent(service)
    service.engine.max_news_gap = None
    assert service.check_sentiment([game("Arsenal")]) == {"candidates": [game("Arsenal")], "checked": 0, "errors": []}
    assert agent.asked == []


# ---------- hasilnya diukur ----------
def test_refused_bets_are_followed_up(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    Agent(service, Arsenal=(-1, 1), Burnley=(-2, 0))
    games = [game("Arsenal"), game("Burnley")]
    service.ledger.upsert_matches([make_match("EPL", Sport.SOCCER, g.kickoff, g.home_team, g.away_team) for g in games])
    for _ in range(2):  # dijalankan ulang pada hari yang sama: tetap dihitung satu kali per laga
        service.decide(service.check_sentiment(games)["candidates"])
    assert service.account()["summary"]["vetoed"] == {"n_bets": 2, "wins": 0, "losses": 0, "pending": 2, "roi": None}
    clock[0] += timedelta(hours=10)
    service.ledger.upsert_matches([make_match("EPL", Sport.SOCCER, games[0].kickoff, "Arsenal", "Chelsea", 2, 0),
                                   make_match("EPL", Sport.SOCCER, games[1].kickoff, "Burnley", "Chelsea", 0, 3)])
    assert service.account()["summary"]["vetoed"] == {"n_bets": 2, "wins": 1, "losses": 1, "pending": 0, "roi": 0.0}


def test_manual_bets_and_excel_proposals_are_never_asked(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    agent = Agent(service, Arsenal=(-2, 2))
    match = make_match("EPL", Sport.SOCCER, NOW + timedelta(hours=5), "Arsenal", "Chelsea")
    service.ledger.upsert_matches([match])
    service.set_odds(match.match_id, 2.0, 3.6, 3.9)
    service.picks(record=False)
    placed, = service.place_bets(manual=[ManualPick(match_id=match.match_id, selection="home", stake=20_000)])["decisions"]
    assert placed["action"] == "bet" and agent.asked == []
