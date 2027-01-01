from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from edge_sim.common.schemas import Decision, Match, NewsSignal, OddsQuote, Sport
from edge_sim.ledger.db import Ledger

NOW = datetime(2027, 1, 1, 5, 0, tzinfo=timezone.utc)
KICKOFF = NOW + timedelta(hours=6)


def make_match(match_id="EPL:1", **scores) -> Match:
    return Match(match_id=match_id, league="EPL", sport=Sport.SOCCER, kickoff=KICKOFF,
                 home_team="Arsenal", away_team="Chelsea", **scores)


def make_decision(match_id="EPL:1", action="bet", stake=200_000.0) -> Decision:
    return Decision(match_id=match_id, market="1X2", selection="home", odds=2.5, p_model=0.5, edge=0.25,
                    stake=stake if action == "bet" else 0.0, alasan="uji", action=action, reason_code="ok",
                    league="EPL", home_team="Arsenal", away_team="Chelsea", kickoff=KICKOFF)


@pytest.fixture
def ledger(tmp_path):
    return Ledger(f"sqlite:///{(tmp_path / 'ledger.db').as_posix()}")


def place(ledger, account, decision):
    ledger.add_rows([ledger.decision_row(account.id, decision, Sport.SOCCER, NOW)])


def test_settle_win_updates_bankroll_and_day_state(ledger):
    account = ledger.active_account(10_000_000, NOW)
    place(ledger, account, make_decision())
    assert ledger.open_exposure(account.id) == 200_000
    assert ledger.equity(account.id) == 10_000_000

    settled = ledger.settle_match(make_match(home_score=2, away_score=0), NOW + timedelta(hours=9))
    assert [(r.status, r.pnl, r.bankroll_after) for r in settled] == [("won", 300_000, 10_300_000)]
    assert ledger.equity(account.id) == 10_300_000
    assert ledger.open_exposure(account.id) == 0

    today = ledger.day_state(account.id, NOW + timedelta(hours=9), "Asia/Jakarta")
    assert (today.start_bankroll, today.exposure, today.realized_pnl) == (10_000_000, 200_000, 300_000)
    tomorrow = ledger.day_state(account.id, NOW + timedelta(days=1), "Asia/Jakarta")
    assert (tomorrow.start_bankroll, tomorrow.exposure, tomorrow.realized_pnl) == (10_300_000, 0, 0)

    # Menyelesaikan lagi tidak menggandakan laba.
    assert ledger.settle_match(make_match(home_score=2, away_score=0), NOW + timedelta(hours=10)) == []
    assert ledger.equity(account.id) == 10_300_000


def test_settle_loss_and_missing_score(ledger):
    account = ledger.active_account(10_000_000, NOW)
    place(ledger, account, make_decision())
    with pytest.raises(ValueError):
        ledger.settle_match(make_match(), NOW)
    ledger.settle_match(make_match(home_score=0, away_score=0), NOW + timedelta(hours=9))
    assert ledger.equity(account.id) == 9_800_000


def test_duplicate_bet_rejected_by_database(ledger):
    account = ledger.active_account(10_000_000, NOW)
    place(ledger, account, make_decision())
    place(ledger, account, make_decision(action="skip"))  # keputusan dilewati boleh berulang
    place(ledger, account, make_decision(action="skip"))
    with pytest.raises(IntegrityError):
        place(ledger, account, make_decision())
    assert len(ledger.decisions(account.id)) == 3


def test_reset_keeps_old_records(ledger):
    first = ledger.active_account(10_000_000, NOW)
    place(ledger, first, make_decision())
    second = ledger.reset_account(5_000_000, NOW)
    assert ledger.active_account(10_000_000, NOW).id == second.id != first.id
    assert ledger.equity(second.id) == 5_000_000
    assert len(ledger.decisions(first.id)) == 1
    place(ledger, second, make_decision())  # akun baru boleh memasang laga yang sama


def test_closing_odds_only_before_kickoff(ledger):
    account = ledger.active_account(10_000_000, NOW)
    place(ledger, account, make_decision())
    late = OddsQuote(match_id="EPL:1", kind="closing", captured_at=KICKOFF + timedelta(minutes=1),
                     home=1.5, draw=3.4, away=3.6)
    assert ledger.set_closing(late, "shin") == 0
    good = late.model_copy(update={"captured_at": KICKOFF - timedelta(minutes=5), "home": 2.0})
    assert ledger.set_closing(good, "shin") == 1
    row = ledger.decisions(account.id)[0]
    assert row.closing_odds == 2.0 and 0 < row.closing_prob < 0.5


def test_matches_odds_and_news_round_trip(ledger):
    ledger.upsert_matches([make_match()], "uji")
    ledger.upsert_matches([make_match(home_score=1, away_score=1)])
    stored = ledger.get_match("EPL:1")
    assert stored.result == "draw" and stored.kickoff == KICKOFF
    # Pembaruan tanpa skor tidak menghapus skor yang sudah ada.
    ledger.upsert_matches([make_match()])
    assert ledger.get_match("EPL:1").finished

    for minutes, price in ((30, 2.0), (10, 2.2)):
        quote = OddsQuote(match_id="EPL:1", captured_at=NOW - timedelta(minutes=minutes),
                          home=price, draw=3.4, away=3.6)
        ledger.add_odds(quote, "manual")
    latest, source = ledger.latest_odds("EPL:1")
    assert (latest.home, source) == (2.2, "manual")
    assert ledger.latest_odds("EPL:1", before=NOW - timedelta(minutes=20))[0].home == 2.0
    assert ledger.latest_odds("EPL:1", kind="closing") is None

    signal = NewsSignal(match_id="EPL:1", team="Arsenal", impact=-1, confidence=0.7,
                        absent_players=["A"], sources=["https://example.com"], as_of=NOW, origin="llm")
    ledger.add_news([signal])
    assert ledger.news_for("EPL:1") == [signal]
