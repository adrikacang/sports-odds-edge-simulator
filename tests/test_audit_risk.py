"""Regresi audit: batas risiko (konkurensi, identitas laga, pergantian hari) dan Decision API."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from audit_helpers import NOW, cand, make_service
from edge_sim.common.schemas import Match, Sport
from edge_sim.data_sources.history import LeagueData, make_match

LATER = NOW + timedelta(hours=6)
LIMIT = 600_000  # 6% x 10 juta


def _staked(service) -> float:
    return sum(b.stake for b in service.ledger.decisions(service.account_row().id, action="bet"))


def _meet(barrier: threading.Barrier) -> None:
    try:
        barrier.wait(timeout=2)
    except threading.BrokenBarrierError:
        pass  # perbaikan yang benar membuat pihak kedua menunggu di luar


def test_daily_exposure_holds_across_two_processes(tmp_path, monkeypatch):
    """Web, Decision API, Odds Service dan CLI adalah proses terpisah dengan DB yang sama."""
    clock = [NOW]
    first = make_service(tmp_path, monkeypatch, clock)
    second = make_service(tmp_path, monkeypatch, clock)  # Ledger (dan lock) terpisah
    first.account_row()
    barrier = threading.Barrier(2)
    for service in (first, second):
        original = service.ledger.day_state

        def slow(*args, _original=original):
            state = _original(*args)
            _meet(barrier)
            return state

        monkeypatch.setattr(service.ledger, "day_state", slow)
    batches = [[cand("EPL:a", "A", "B", LATER), cand("EPL:b", "C", "D", LATER)],
               [cand("EPL:c", "E", "F", LATER), cand("EPL:d", "G", "H", LATER)]]
    threads = [threading.Thread(target=s.decide, args=(b,)) for s, b in zip((first, second), batches)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert _staked(first) <= LIMIT


def test_same_fixture_with_two_ids_in_one_batch_bets_once(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    service.decide([cand("EPL:source-a", "Arsenal", "Chelsea", LATER),
                    cand("EPL:source-b", "Arsenal FC", "Chelsea FC", LATER + timedelta(hours=1))])
    assert len(service.ledger.decisions(service.account_row().id, action="bet")) == 1


def test_decide_across_midnight_keeps_previous_day_limit(tmp_path, monkeypatch):
    jakarta = ZoneInfo("Asia/Jakarta")
    before = datetime(2026, 9, 1, 23, 59, 59, tzinfo=jakarta).astimezone(timezone.utc)
    clock = [before - timedelta(hours=1)]
    service = make_service(tmp_path, monkeypatch, clock)
    kickoff = before + timedelta(days=1)
    service.decide([cand(f"EPL:{i}", f"H{i}", f"A{i}", kickoff) for i in range(3)])
    assert _staked(service) == LIMIT

    calls = iter([before])  # panggilan pertama sebelum tengah malam, sisanya sesudahnya
    service.now = lambda: next(calls, before + timedelta(seconds=2))
    service.decide([cand("EPL:late", "X", "Y", kickoff)])
    day = [b for b in service.ledger.decisions(service.account_row().id, action="bet")
           if b.decided_at.astimezone(jakarta).date() == before.astimezone(jakarta).date()]
    assert sum(b.stake for b in day) <= LIMIT


def test_concurrent_first_requests_create_one_account(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    barrier = threading.Barrier(2)
    original = service.ledger.create_account

    def slow(*args):
        _meet(barrier)
        return original(*args)

    monkeypatch.setattr(service.ledger, "create_account", slow)
    ids: list[int] = []
    threads = [threading.Thread(target=lambda: ids.append(service.account_row().id)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert len(set(ids)) == 1


def test_decide_does_not_trust_client_kickoff(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    started = make_match("EPL", Sport.SOCCER, NOW - timedelta(hours=1), "Arsenal", "Chelsea")
    service.ledger.upsert_matches([started])
    service.decide([cand(started.match_id, "Arsenal", "Chelsea", LATER)])
    assert service.ledger.decisions(service.account_row().id, action="bet") == []


def _try(call) -> None:
    try:
        call()
    except (ValueError, KeyError):
        pass  # menolak masukan adalah perilaku yang benar


def test_unknown_league_cannot_break_score_checking(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    _try(lambda: service.decide([cand("XXX:1", "A", "B", LATER, league="XXX")]))
    clock[0] = LATER + timedelta(hours=3)
    service.check_scores()  # sekarang: KeyError -> 404 untuk SEMUA liga, permanen


def test_league_field_cannot_write_outside_history_folder(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    _try(lambda: service.decide([cand("evil:1", "A", "B", LATER, league="../pwned")]))
    clock[0] = LATER + timedelta(hours=3)
    _try(lambda: service.add_result("evil:1", 1, 0))
    assert not (tmp_path / "data" / "pwned.json").exists()


def test_closing_and_result_follow_fixture_when_source_id_differs(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    service.decide([cand("EPL:odds-id", "Arsenal", "Chelsea", LATER)])
    history = Match(match_id="EPL:history-id", league="EPL", sport=Sport.SOCCER,
                    kickoff=LATER + timedelta(hours=1), home_team="Arsenal", away_team="Chelsea")
    service.history.save(LeagueData(league="EPL", matches=[history]))

    service.set_odds("EPL:history-id", 1.9, 3.5, 4.2, kind="closing")
    bet = service.ledger.decisions(service.account_row().id, action="bet")[0]
    assert bet.closing_odds == 1.9

    clock[0] = LATER + timedelta(hours=4)
    assert len(service.add_result("EPL:history-id", 2, 0)["settled"]) == 1
