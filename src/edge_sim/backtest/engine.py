"""Backtest walk-forward berbasis peristiwa, tanpa kebocoran data.

Aturan anti-leakage:
1. Keputusan dibuat pada `kickoff - decision_lead_minutes`.
2. Model hanya dilatih dengan laga yang SUDAH SELESAI saat model dipasang (paling lambat waktu keputusan).
3. Hanya berita dengan `as_of` <= waktu keputusan dan odds `decision` yang ditangkap sebelum itu.
4. Closing odds hanya untuk evaluasi (CLV), tidak pernah untuk keputusan.
5. Hasil laga baru memengaruhi bankroll setelah laga selesai (kickoff + durasi).
"""

from __future__ import annotations

import heapq
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..common.config import Settings
from ..common.logging import get_logger
from ..common.schemas import Decision, Match, NewsSignal, OddsQuote, Sport
from ..decision.engine import DecisionEngine
from ..decision.risk import DayState
from ..models import build_model, default_model
from ..odds.candidates import build_candidates
from ..odds.margin import fair_probabilities

log = get_logger("backtest")


@dataclass
class BetRecord:
    decision: Decision
    decided_at: datetime
    closing_odds: float | None
    closing_prob: float | None
    home_score: int
    away_score: int
    won: bool
    pnl: float
    settle_at: datetime
    bankroll_after: float = 0.0

    @property
    def clv(self) -> float | None:
        return None if not self.closing_odds else self.decision.odds / self.closing_odds - 1

    @property
    def clv_fair(self) -> float | None:
        return None if self.closing_prob is None else self.decision.odds * self.closing_prob - 1


@dataclass
class PredictionRecord:
    match_id: str
    league: str
    decided_at: datetime
    outcome: str
    model: dict[str, float]
    base: dict[str, float]
    market: dict[str, float]
    closing: dict[str, float] | None


@dataclass
class BacktestResult:
    initial_bankroll: float
    final_bankroll: float = 0.0
    decisions: list[Decision] = field(default_factory=list)
    decided_at: list[datetime] = field(default_factory=list)
    bets: list[BetRecord] = field(default_factory=list)
    predictions: list[PredictionRecord] = field(default_factory=list)
    equity: list[tuple[datetime, float]] = field(default_factory=list)
    params: dict = field(default_factory=dict)


def _pick_quote(quotes: list[OddsQuote], kind: str, cutoff: datetime) -> OddsQuote | None:
    usable = [q for q in quotes if q.kind == kind and q.captured_at <= cutoff]
    return max(usable, key=lambda q: q.captured_at) if usable else None


def run_backtest(
    matches: list[Match],
    quotes: dict[str, list[OddsQuote]],
    signals: dict[str, list[NewsSignal]],
    settings: Settings,
    *,
    initial_bankroll: float | None = None,
    soccer_model: str | None = None,
    basketball_model: str | None = None,
    use_news: bool = True,
    leagues: list[str] | None = None,
    start: date | None = None,
    end: date | None = None,
) -> BacktestResult:
    bankroll = float(initial_bankroll or settings.app.initial_bankroll)
    if bankroll <= 0:
        raise ValueError("modal awal harus lebih dari 0")
    tz = ZoneInfo(settings.app.timezone)
    lead = timedelta(minutes=settings.odds.decision_lead_minutes)
    chosen = {
        Sport.SOCCER: soccer_model or default_model(Sport.SOCCER, settings.model),
        Sport.BASKETBALL: basketball_model or default_model(Sport.BASKETBALL, settings.model),
    }
    wanted = set(leagues) if leagues else None

    # Riwayat per liga, diurutkan menurut waktu SELESAI (itulah saat hasil menjadi diketahui).
    finished: dict[str, list[tuple[datetime, Match]]] = defaultdict(list)
    events: list[tuple[datetime, str, Match, OddsQuote]] = []
    for match in matches:
        if wanted is not None and match.league not in wanted:
            continue
        if not match.finished:
            continue
        finished[match.league].append((match.kickoff + settings.backtest.duration(match.sport), match))
        day = match.kickoff.astimezone(tz).date()
        if (start and day < start) or (end and day > end):
            continue
        decided_at = match.kickoff - lead
        quote = _pick_quote(quotes.get(match.match_id, []), "decision", decided_at)
        if quote is not None:
            events.append((decided_at, match.match_id, match, quote))
    for items in finished.values():
        items.sort(key=lambda item: (item[0], item[1].match_id))
    finish_times = {league: [t for t, _ in items] for league, items in finished.items()}
    events.sort(key=lambda e: (e[0], e[1]))

    engine = DecisionEngine(settings.risk)
    result = BacktestResult(initial_bankroll=bankroll)
    result.params = {
        "soccer_model": chosen[Sport.SOCCER],
        "basketball_model": chosen[Sport.BASKETBALL],
        "use_news": use_news,
        "leagues": sorted(wanted) if wanted else sorted(finished),
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "decision_lead_minutes": settings.odds.decision_lead_minutes,
        "margin_method": settings.odds.margin_method,
    }

    priced = identical = 0
    equity = bankroll
    open_stake = 0.0
    pending: list[tuple[datetime, int, BetRecord]] = []
    day_state: DayState | None = None
    models: dict[str, tuple[date, object]] = {}
    sequence = 0

    def roll_day(moment: datetime) -> DayState:
        nonlocal day_state
        today = moment.astimezone(tz).date()
        if day_state is None or day_state.day != today:
            day_state = DayState(today, equity)
        return day_state

    def settle_until(moment: datetime | None) -> None:
        nonlocal equity, open_stake
        while pending and (moment is None or pending[0][0] <= moment):
            when, _, bet = heapq.heappop(pending)
            state = roll_day(when)
            equity += bet.pnl
            state.realized_pnl += bet.pnl
            open_stake -= bet.decision.stake
            bet.bankroll_after = equity
            result.equity.append((when, equity))

    for decided_at, match_id, match, quote in events:
        settle_until(decided_at)
        state = roll_day(decided_at)

        day_key = decided_at.astimezone(tz).date()
        cached = models.get(match.league)
        if cached is None or cached[0] != day_key:
            known = bisect_right(finish_times[match.league], decided_at)
            train = [m for _, m in finished[match.league][:known]]
            if len(train) < settings.model.min_train_matches:
                continue
            model = build_model(chosen[match.sport], match.sport, settings.model).fit(train, decided_at)
            models[match.league] = (day_key, model)
        model = models[match.league][1]

        prediction = model.predict(match.home_team, match.away_team, match.kickoff)
        match_signals = signals.get(match_id, []) if use_news else []
        candidates, adjusted, market, _ = build_candidates(
            match, prediction, quote, match_signals, decided_at, settings, model.name
        )
        decision = engine.decide(candidates, state, equity, equity - open_stake)[0]
        result.decisions.append(decision)
        result.decided_at.append(decided_at)

        closing = _pick_quote(quotes.get(match_id, []), "closing", match.kickoff)
        if closing:
            priced += 1
            identical += closing.prices(match.sport) == quote.prices(match.sport)
        closing_probs = (
            fair_probabilities(closing.prices(match.sport), settings.odds.margin_method) if closing else None
        )
        result.predictions.append(
            PredictionRecord(match_id, match.league, decided_at, match.result, adjusted,
                             prediction.probs, market, closing_probs)
        )

        if decision.action == "bet":
            won = decision.selection == match.result
            pnl = decision.stake * (decision.odds - 1) if won else -decision.stake
            bet = BetRecord(
                decision=decision, decided_at=decided_at,
                closing_odds=closing.prices(match.sport)[decision.selection] if closing else None,
                closing_prob=closing_probs[decision.selection] if closing_probs else None,
                home_score=match.home_score, away_score=match.away_score, won=won, pnl=pnl,
                settle_at=match.kickoff + settings.backtest.duration(match.sport),
            )
            result.bets.append(bet)
            open_stake += decision.stake
            sequence += 1
            heapq.heappush(pending, (bet.settle_at, sequence, bet))

    settle_until(None)
    # Dataset "closing saja": harga keputusan sama persis dengan closing, jadi CLV tidak bermakna.
    result.params["closing_only"] = bool(priced) and identical >= 0.99 * priced
    result.final_bankroll = equity
    if result.decided_at:
        result.equity.insert(0, (result.decided_at[0], bankroll))
    else:
        result.equity.insert(0, (datetime.now(timezone.utc), bankroll))
    log.info(
        "backtest selesai",
        extra={"matches": len(result.predictions), "bets": len(result.bets), "final_bankroll": equity},
    )
    return result
