"""Kinerja taruhan virtual di ledger (paper trading): ringkasan, kurva bankroll, per hari, dan rincian per kelompok."""

from __future__ import annotations

from collections import defaultdict
from datetime import tzinfo
from typing import Callable, Iterable

from ..decision.engine import MANUAL
from ..ledger.db import SETTLED, AccountRow, DecisionRow
from .metrics import bootstrap_roi, max_drawdown, verdict

ODDS_BANDS = ((2.0, "di bawah 2,00"), (3.0, "2,00 - 2,99"), (5.0, "3,00 - 4,99"), (float("inf"), "5,00 ke atas"))


def source_of(bet: DecisionRow) -> str:
    return MANUAL if bet.reason_code == MANUAL else "model"


def clv_of(bet: DecisionRow) -> float | None:
    return bet.odds / bet.closing_odds - 1 if bet.closing_odds and bet.status != "void" else None


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _settled(bets: Iterable[DecisionRow]) -> list[DecisionRow]:
    """Taruhan yang sudah menang atau kalah, urut menurut jam laganya."""
    return sorted((b for b in bets if b.status in SETTLED), key=lambda b: (b.kickoff, b.id))


def summarize_bets(bets: Iterable[DecisionRow]) -> dict:
    bets = list(bets)
    done = _settled(bets)
    wins = sum(b.status == "won" for b in done)
    staked, profit = sum(b.stake for b in done), sum(b.pnl or 0.0 for b in done)
    clvs = [clv for b in bets if (clv := clv_of(b)) is not None]
    rated = [b.p_model for b in done if b.p_model is not None]
    return {
        "n_bets": len(bets), "settled": len(done), "wins": wins, "losses": len(done) - wins,
        "pending": sum(b.status == "pending" for b in bets), "staked": staked, "profit": profit,
        "roi": profit / staked if staked else None,
        "hit_rate": wins / len(done) if done else None,
        # Berapa yang seharusnya menang bila peluang model benar. Kosong bila ada taruhan tanpa peluang model.
        "expected_wins": sum(rated) if done and len(rated) == len(done) else None,
        "clv_mean": _mean(clvs), "clv_count": len(clvs), "clv_beat_rate": _mean([float(clv > 0) for clv in clvs]),
    }


def equity_curve(account: AccountRow, bets: Iterable[DecisionRow]) -> list[dict]:
    """Bankroll sesudah tiap taruhan selesai. Kosong bila belum ada yang selesai."""
    done = _settled(bets)
    if not done:
        return []
    bankroll = account.initial_bankroll
    points = [{"t": min(min(b.decided_at, b.kickoff) for b in done), "bankroll": bankroll}]
    for bet in done:
        bankroll += bet.pnl or 0.0
        points.append({"t": bet.kickoff, "bankroll": bankroll})
    return points


def daily(account: AccountRow, bets: Iterable[DecisionRow], tz: tzinfo) -> list[dict]:
    """Hasil per hari laga menurut waktu setempat, terbaru dulu."""
    days: dict[str, list[DecisionRow]] = defaultdict(list)
    for bet in _settled(bets):
        days[bet.kickoff.astimezone(tz).date().isoformat()].append(bet)
    rows, bankroll = [], account.initial_bankroll
    for day, group in days.items():
        summary = summarize_bets(group)
        bankroll += summary["profit"]
        rows.append({"date": day, **summary, "bankroll": bankroll})
    return rows[::-1]


def _band(bet: DecisionRow) -> str:
    return next(label for limit, label in ODDS_BANDS if bet.odds < limit)


def grouped(bets: Iterable[DecisionRow], key: Callable[[DecisionRow], str], order: Iterable[str] = ()) -> list[dict]:
    """Ringkasan per kelompok, menurut `order`; kelompok lain diurutkan dari yang taruhannya terbanyak."""
    groups: dict[str, list[DecisionRow]] = defaultdict(list)
    for bet in bets:
        groups[key(bet)].append(bet)
    rank = {name: i for i, name in enumerate(order)}
    names = sorted(groups, key=lambda name: (rank.get(name, len(rank)), -len(groups[name]), name))
    return [{"key": name, **summarize_bets(groups[name])} for name in names]


def account_report(account: AccountRow, bets: list[DecisionRow], tz: tzinfo) -> dict:
    """Semua angka halaman Analytics untuk satu akun (tanpa daftar taruhannya)."""
    done, equity = _settled(bets), equity_curve(account, bets)
    summary = summarize_bets(bets)
    low, high = bootstrap_roi([b.stake for b in done], [b.pnl or 0.0 for b in done])
    fair = [b.odds * b.closing_prob - 1 for b in bets if b.closing_prob and b.status != "void"]
    summary |= {"roi_ci_low": low, "roi_ci_high": high, "clv_fair_mean": _mean(fair),
                "max_drawdown": max_drawdown([p["bankroll"] for p in equity]) if equity else None}
    return {
        "id": account.id, "active": not account.archived, "created_at": account.created_at,
        "initial_bankroll": account.initial_bankroll, "bankroll": account.initial_bankroll + summary["profit"],
        "summary": summary,
        "verdict": verdict({**summary, "n_bets": len(done)}) if done else None,
        "equity": equity, "daily": daily(account, bets, tz),
        "groups": {
            "source": grouped(bets, source_of, ("model", MANUAL)),
            "league": grouped(bets, lambda b: b.league),
            "selection": grouped(bets, lambda b: b.selection, ("home", "draw", "away")),
            "odds": grouped(bets, _band, [label for _, label in ODDS_BANDS]),
        },
    }
