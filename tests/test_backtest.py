"""Backtest walk-forward: bebas kebocoran, patuh batas risiko, dan deterministik."""

from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from edge_sim.backtest.engine import run_backtest
from edge_sim.common.config import load_settings
from edge_sim.common.schemas import NewsSignal, OddsQuote
from edge_sim.data_sources.csv_dataset import Dataset, load_dataset, write_dataset
from edge_sim.data_sources.synthetic import generate

from helpers import ROOT


@pytest.fixture(scope="module")
def settings():
    return load_settings(ROOT / "config.yaml")


@pytest.fixture(scope="module")
def dataset():
    return generate(seed=7)


@pytest.fixture(scope="module")
def baseline(dataset, settings):
    return run_backtest(dataset.matches, dataset.quotes, dataset.signals, settings)


def _signature(result, until):
    rows = []
    for decision, at in zip(result.decisions, result.decided_at):
        if at < until:
            rows.append((decision.match_id, at, decision.action, decision.selection, decision.stake,
                         decision.p_model, decision.odds))
    return rows


def test_future_information_does_not_change_past_decisions(dataset, settings, baseline):
    cutoff = baseline.decided_at[len(baseline.decided_at) // 2]
    duration = timedelta(hours=3)
    matches, quotes, signals = [], {}, {}
    for m in dataset.matches:
        decided_at = m.kickoff - timedelta(minutes=settings.odds.decision_lead_minutes)
        # Skor yang BELUM diketahui pada waktu cutoff diacak.
        if m.kickoff + duration >= cutoff:
            m = m.model_copy(update={"home_score": (m.away_score or 0) + 3, "away_score": m.home_score})
        matches.append(m)
        items = []
        for q in dataset.quotes[m.match_id]:
            # Closing odds semua laga, dan odds keputusan laga sesudah cutoff, diubah.
            if q.kind == "closing" or decided_at >= cutoff:
                q = q.model_copy(update={"home": q.away, "away": q.home})
            items.append(q)
        quotes[m.match_id] = items
        signals[m.match_id] = list(dataset.signals.get(m.match_id, []))
        # Berita yang terbit SESUDAH waktu keputusan tidak boleh terbaca.
        signals[m.match_id].append(
            NewsSignal(match_id=m.match_id, team=m.home_team, impact=-2, confidence=1.0,
                       as_of=decided_at + timedelta(minutes=1))
        )
        # Odds yang ditangkap sesudah waktu keputusan tidak boleh dipakai.
        quotes[m.match_id].append(
            OddsQuote(match_id=m.match_id, kind="decision", captured_at=decided_at + timedelta(minutes=1),
                      home=50.0, draw=50.0, away=50.0)
        )
    changed = run_backtest(matches, quotes, signals, settings)

    before = _signature(baseline, cutoff)
    assert len(before) > 300
    assert _signature(changed, cutoff) == before


def test_missing_decision_odds_means_no_bet(dataset, settings):
    result = run_backtest(dataset.matches, {}, {}, settings)
    assert result.decisions == [] and result.bets == []
    assert result.final_bankroll == settings.app.initial_bankroll


def test_risk_limits_hold_for_every_day(baseline, settings):
    tz = ZoneInfo(settings.app.timezone)
    risk = settings.risk
    events = sorted(
        [(b.settle_at, 0, b) for b in baseline.bets] + [(b.decided_at, 1, b) for b in baseline.bets],
        key=lambda e: (e[0], e[1]),
    )
    equity = baseline.initial_bankroll
    start, exposure, realized = {}, defaultdict(float), defaultdict(float)
    for when, is_decision, bet in events:
        day = when.astimezone(tz).date()
        start.setdefault(day, equity)
        if not is_decision:
            equity += bet.pnl
            realized[day] += bet.pnl
            continue
        stake = bet.decision.stake
        assert bet.decision.edge >= risk.min_edge - 1e-9
        assert bet.decision.confidence >= risk.min_confidence - 1e-9
        assert stake <= risk.max_stake_pct * start[day] + 1e-6
        assert stake >= risk.min_stake
        exposure[day] += stake
        assert exposure[day] <= risk.max_daily_exposure_pct * start[day] + 1e-6
        # Tidak boleh ada taruhan baru setelah stop-loss hari itu tersentuh.
        assert realized[day] > -risk.daily_stop_loss_pct * start[day]
    assert equity == pytest.approx(baseline.final_bankroll)
    assert baseline.final_bankroll > 0


def test_at_most_one_bet_per_match(baseline):
    ids = [b.decision.match_id for b in baseline.bets]
    assert len(ids) == len(set(ids))


def test_deterministic_and_news_switch(dataset, settings, baseline):
    again = run_backtest(dataset.matches, dataset.quotes, dataset.signals, settings)
    assert [d.model_dump() for d in again.decisions] == [d.model_dump() for d in baseline.decisions]
    without = run_backtest(dataset.matches, dataset.quotes, dataset.signals, settings, use_news=False)
    assert all(d.news_shift == 0 for d in without.decisions)
    assert any(abs(d.news_shift) > 0 for d in baseline.decisions)
    assert all(abs(d.news_shift) <= settings.news_adjustment.max_shift + 1e-12 for d in baseline.decisions)


def test_date_and_league_filter(dataset, settings, baseline):
    start = baseline.decided_at[len(baseline.decided_at) // 2].date()
    result = run_backtest(dataset.matches, dataset.quotes, dataset.signals, settings,
                          leagues=["NBA-SIM"], start=start)
    assert result.bets
    assert {p.league for p in result.predictions} == {"NBA-SIM"}
    # Riwayat sebelum tanggal mulai tetap dipakai untuk melatih model.
    assert all(d.confidence == 1.0 for d in result.decisions)


def test_csv_round_trip(tmp_path, dataset, settings, baseline):
    write_dataset(tmp_path, dataset)
    loaded = load_dataset(tmp_path)
    assert len(loaded.matches) == len(dataset.matches)
    result = run_backtest(loaded.matches, loaded.quotes, loaded.signals, settings)
    assert result.final_bankroll == pytest.approx(baseline.final_bankroll)


def test_bad_csv_reports_file_and_line(tmp_path, dataset):
    write_dataset(tmp_path, Dataset(dataset.matches[:3], dataset.quotes, dataset.signals))
    path = tmp_path / "odds.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[2] = lines[2].replace(lines[2].split(",")[4], "0.5")
    path.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(ValueError, match="odds.csv baris 3"):
        load_dataset(tmp_path)
