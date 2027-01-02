"""Paper trading (simulasi): laga mendatang, odds, berita, keputusan virtual, skor, dan closing line.

Dipakai bersama oleh halaman web, Odds Service (n8n), Decision API, MCP server, dan CLI.
"""

from __future__ import annotations

import math
import os
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable
from zoneinfo import ZoneInfo

from ..common.config import Settings, load_settings
from ..common.logging import get_logger
from ..common.schemas import Candidate, Decision, ManualPick, Match, NewsSignal, OddsQuote, Sentiment, Sport
from ..common.teams import slug
from ..data_sources.history import (
    HistoryStore, fixture_key, make_match, merge_matches, season_part, season_start_year,
)
from ..data_sources.http import Fetch, SourceError, http_fetch
from ..data_sources.live_scores import REFRESH_SECONDS, STOPPED, LiveScore, LiveScores, live_state
from ..data_sources.odds_providers import ApifyOdds, TheOddsApi
from ..decision.engine import MANUAL as MANUAL_BET
from ..decision.engine import SENTIMENT, DecisionEngine
from ..decision.risk import DayState
from ..evaluation.paper import account_report, clv_of, equity_curve, source_of, summarize_bets
from ..export.excel import PROPOSED, read_odds_sheet, write_picks_workbook
from ..ledger.db import DecisionRow, Ledger
from ..models import AVAILABLE, build_model, default_model, model_confidence
from ..models.base import Prediction
from ..models.cross_league import CrossLeagueModel
from ..odds.candidates import build_candidates, could_clear_edge
from ..odds.margin import fair_probabilities, overround, plausible
from ..odds.news_adjust import adjust_for_news, latest_signal
from ..tournament.champions_league import forecast, read_season

log = get_logger("live")

MANUAL = "manual"
_LIVE_WINDOW = timedelta(hours=4)  # sesudah itu skor langsung tidak dicari lagi


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def same_fixture(sport: Sport, a_home: str, a_away: str, a_time: datetime,
                 b_home: str, b_away: str, b_time: datetime) -> bool:
    return (slug(a_home) == slug(b_home) and slug(a_away) == slug(b_away)
            and abs(a_time - b_time) <= sport.fixture_tolerance)


def find_match(matches: Iterable[Match], home: str, away: str, kickoff: datetime) -> Match | None:
    found = [m for m in matches
             if same_fixture(m.sport, m.home_team, m.away_team, m.kickoff, home, away, kickoff)]
    return min(found, key=lambda m: abs(m.kickoff - kickoff)) if found else None


class LiveService:
    def __init__(
        self,
        settings: Settings | None = None,
        ledger: Ledger | None = None,
        history: HistoryStore | None = None,
        harness=None,
        fetch: Fetch | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self.settings = settings or load_settings()
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.fetch = fetch or http_fetch
        self.ledger = ledger or Ledger(self.settings.database_url())
        self.history = history or HistoryStore(self.settings, fetch=self.fetch, now=self.now)
        self.live_scores = LiveScores(self.history)
        gate = self.settings.sentiment
        self.engine = DecisionEngine(self.settings.risk, gate.max_gap if gate.enabled else None)
        self._harness = harness
        self._models: dict[str, tuple[tuple, object]] = {}
        self._champions: dict[str, tuple[tuple, dict]] = {}
        self._synced: dict[str, tuple[datetime, str | None]] = {}
        self._refresh: dict[str, dict] = {}
        self._refresh_lock = threading.Lock()

    # ================================================================ dasar
    def league(self, key: str):
        cfg = self.settings.leagues.get(key)
        if cfg is None:
            raise KeyError(f"liga tidak dikenal: {key}")
        return cfg

    def provider(self, league: str):
        """Sumber odds otomatis untuk liga ini, atau None (isi manual)."""
        cfg = self.league(league)
        actor, token = self.settings.odds.apify.get(league), Settings.secret("APIFY_TOKEN")
        if actor and token:
            return ApifyOdds(token, actor, self.fetch)
        key = Settings.secret("ODDS_API_KEY")
        if cfg.odds_api_key and key:
            return TheOddsApi(key, self.settings.odds.regions, self.settings.odds.price_rule, self.fetch)
        return None

    def account_row(self):
        return self.ledger.active_account(self.settings.app.initial_bankroll, self.now())

    def schedule(self, league: str) -> list[Match]:
        """Riwayat + jadwal dari berkas, ditambah laga yang hanya diketahui dari sumber odds."""
        data = self.history.load(league)
        history, postponed, cup = data.matches, set(data.postponed), self.league(league).cup
        by_pair: dict[tuple[str, str], list[Match]] = {}
        for m in history:
            by_pair.setdefault((slug(m.home_team), slug(m.away_team)), []).append(m)

        def superseded(match: Match) -> bool:
            if match.sport is Sport.SOCCER and fixture_key(match, cup) in postponed:
                return True
            for other in by_pair.get((slug(match.home_team), slug(match.away_team)), []):
                if abs(other.kickoff - match.kickoff) <= match.sport.fixture_tolerance:
                    return True
                # Sepak bola: pasangan ini hanya sekali per musim, jadi jadwal lama sudah dipindahkan.
                if match.sport is Sport.SOCCER and fixture_key(other, cup)[2] == fixture_key(match, cup)[2]:
                    return True
            return False

        extra = [m for m in self.ledger.matches(league) if not superseded(m)]
        return merge_matches(extra, history)

    def get_match(self, match_id: str) -> Match:
        league = match_id.split(":", 1)[0]
        if league in self.settings.leagues:
            for match in self.history.load(league).matches:
                if match.match_id == match_id:
                    return match
        match = self.ledger.get_match(match_id)
        if match is None:
            raise KeyError(f"laga tidak ditemukan: {match_id}")
        return match

    # ================================================================ model & odds
    def model_for(self, league: str):
        cfg = self.league(league)
        now = self.now()
        data = {key: self.history.load(key) for key in (league, *cfg.strength_leagues)}
        duration = self.settings.backtest.duration(cfg.sport)
        finished = {key: [m for m in item.matches if m.finished and m.kickoff + duration <= now]
                    for key, item in data.items()}
        if len(finished[league]) < self.settings.model.min_train_matches:
            return None
        name = CrossLeagueModel.name if cfg.strength_leagues else default_model(cfg.sport, self.settings.model)
        key = (tuple((data[k].updated_at, len(finished[k])) for k in data), name, now.date())
        cached = self._models.get(league)
        if cached and cached[0] == key:
            return cached[1]
        as_of = now
        if cfg.strength_leagues:
            # Umur laga dihitung sampai akhir hari, jadi simulasi juara memberi angka yang sama sepanjang hari
            # di dashboard, terminal, dan Excel. Laga yang belum selesai sudah disaring di atas.
            as_of = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            model = CrossLeagueModel(
                self.settings.model.cross_league, self._countries(data),
                {k for k in data if self.settings.league_cfg(k).cup}, self.settings.model.history_days,
            )
        else:
            model = build_model(name, cfg.sport, self.settings.model)
        model.fit([m for group in finished.values() for m in group], as_of)
        self._models[league] = (key, model)
        return model

    def _countries(self, data: dict) -> dict[str, str]:
        """Negara tiap klub: dari liga domestiknya dulu (Monaco main di Prancis), lalu dari data kompetisi Eropa."""
        countries: dict[str, str] = {}
        for key, item in data.items():
            country = self.settings.league_cfg(key).country
            if country:
                countries.update({team: country for m in item.matches for team in (m.home_team, m.away_team)})
        for item in data.values():
            for team, country in item.countries.items():
                countries.setdefault(team, country)
        return countries

    def predict(self, match: Match) -> tuple[Prediction, str] | None:
        model = self.model_for(match.league)
        if model is None:
            return None
        extra = {"neutral": True} if match.neutral and isinstance(model, CrossLeagueModel) else {}
        prediction = model.predict(match.home_team, match.away_team, match.kickoff, **extra)
        if not prediction.home_matches or not prediction.away_matches:
            return None  # tim tidak dikenal
        return prediction, model.name

    def current_odds(self, match_id: str) -> tuple[OddsQuote, str] | None:
        """Odds manual yang masih segar diutamakan; selain itu yang terbaru."""
        now = self.now()
        manual = self.ledger.latest_odds(match_id, before=now, source=MANUAL)
        if manual and not self.stale(manual[0]):
            return manual
        return self.ledger.latest_odds(match_id, before=now)

    def stale(self, quote: OddsQuote) -> bool:
        return self.now() - quote.captured_at > timedelta(hours=self.settings.odds.max_age_hours)

    def _no_match_within(self, league: str, days: float) -> bool:
        """Benar bila jadwal yang termuat menjangkau melewati rentang ini dan memang kosong di dalamnya."""
        now = self.now()
        end = now + timedelta(days=days)
        ahead = [m.kickoff for m in self.schedule(league) if not m.finished and m.kickoff > now]
        return bool(ahead) and min(ahead) > end

    def sync_odds(self, league: str, days: float) -> str | None:
        """Ambil odds dari penyedia (dengan cache). Return pesan error bila gagal.

        Tiap panggilan memakai kredit API, jadi liga tanpa laga dalam `days` hari ke depan dilewati.
        """
        provider = self.provider(league)
        if provider is None:
            return None
        now = self.now()
        last = self._synced.get(league)
        if last and now - last[0] < timedelta(minutes=self.settings.odds.cache_minutes):
            return last[1]
        if self._no_match_within(league, days):
            return None
        cfg = self.league(league)
        try:
            events = provider.odds(cfg.odds_api_key or league, cfg.sport)
        except (SourceError, ValueError, KeyError, TypeError) as exc:
            error = f"Gagal mengambil odds {league}: {exc}"
            self._synced[league] = (now, error)
            log.warning("odds gagal", extra={"league": league, "error": str(exc)})
            return error
        self._synced[league] = (now, None)
        known = self.schedule(league)
        for event in events:
            match = find_match(known, event.home, event.away, event.kickoff)
            if match is None:
                match = make_match(league, cfg.sport, event.kickoff, event.home, event.away)
                known.append(match)
            if min(match.kickoff, event.kickoff) <= now:
                continue  # odds setelah kickoff adalah odds live, tidak dipakai
            self.ledger.upsert_matches([match], provider.name)
            self.ledger.add_odds(
                OddsQuote(match_id=match.match_id, bookmaker=event.bookmaker, captured_at=now, **event.prices),
                provider.name,
            )
        log.info("odds disinkronkan", extra={"league": league, "events": len(events)})
        return None

    def set_odds(self, match_id: str, home: float, draw: float | None, away: float, kind: str = "decision") -> dict:
        match = self.get_match(match_id)
        now = self.now()
        if kind == "decision" and match.kickoff <= now:
            raise ValueError("Laga sudah dimulai; odds keputusan tidak bisa diisi lagi.")
        if not all(math.isfinite(float(v)) and float(v) > 1 for v in (home, draw, away) if v is not None):
            raise ValueError("Odds desimal harus berupa angka lebih besar dari 1.")
        captured, bet = now, None
        if kind == "closing":
            bet = self._existing_bet(self._bets(self.account_row().id), match)
            kickoff = min(match.kickoff, bet.kickoff) if bet else match.kickoff
            captured = min(now, kickoff - timedelta(minutes=1))
        quote = OddsQuote(match_id=match_id, bookmaker=MANUAL, kind=kind, captured_at=captured,
                          home=home, draw=draw if match.sport is Sport.SOCCER else None, away=away)
        prices = list(quote.prices(match.sport).values())
        if not plausible(prices):
            raise ValueError(f"Odds tidak wajar (total peluang tersirat {1 + overround(prices):.0%}). Periksa lagi angkanya.")
        self.ledger.upsert_matches([match])
        self.ledger.add_odds(quote, MANUAL)
        if kind == "closing":
            # Taruhan bisa tercatat dengan id laga dari sumber lain.
            for target in {match_id, bet.match_id if bet else match_id}:
                self.ledger.set_closing(quote.model_copy(update={"match_id": target}),
                                        self.settings.odds.margin_method)
        return self.view(match)

    def odds_table(self, league: str, days: float = 7) -> dict:
        """Odds terbaru per laga beserta peluang tersirat, peluang tanpa margin, dan margin bandar."""
        self.league(league)
        error = self.sync_odds(league, days)
        rows = []
        for match in self.upcoming_matches(league, days):
            found = self.current_odds(match.match_id)
            if not found:
                continue
            quote, source = found
            prices = quote.prices(match.sport)
            implied = {k: 1 / v for k, v in prices.items()}
            rows.append({
                "match_id": match.match_id, "home": match.home_team, "away": match.away_team,
                "kickoff": _iso(match.kickoff), "odds": prices, "source": source,
                "captured_at": _iso(quote.captured_at), "implied": implied, "margin": sum(implied.values()) - 1,
                "fair": fair_probabilities(prices, self.settings.odds.margin_method),
            })
        return {"league": league, "matches": rows, "errors": [error] if error else []}

    # ================================================================ penilaian
    def candidates_for(self, match: Match) -> tuple[list[Candidate] | None, str]:
        """(kandidat, "") atau (None, alasan laga tidak bisa dinilai)."""
        now = self.now()
        if match.finished or match.kickoff <= now:
            return None, "laga sudah dimulai"
        predicted = self.predict(match)
        if predicted is None:
            return None, "model belum punya riwayat untuk tim ini (muat data liga)"
        found = self.current_odds(match.match_id)
        if found is None:
            return None, "belum ada odds"
        if self.stale(found[0]):
            return None, f"odds sudah lebih dari {self.settings.odds.max_age_hours:g} jam; perbarui odds"
        prediction, name = predicted
        candidates = build_candidates(match, prediction, found[0], self.ledger.news_for(match.match_id),
                                      now, self.settings, name, self.ledger.sentiment_for(match.match_id))[0]
        return candidates, ""

    def _bets(self, account_id: int) -> list[DecisionRow]:
        return [d for d in self.ledger.decisions(account_id, action="bet") if d.status != "void"]

    def _period(self, league: str, sport: Sport, kickoff: datetime) -> int:
        """Rentang yang pasangan kandang-tandangnya hanya sekali: satu musim, atau satu paruh musim di piala."""
        cfg = self.settings.leagues.get(league)
        return season_part(sport, kickoff, bool(cfg and cfg.cup))

    def _existing_bet(self, bets: list[DecisionRow], match: Match | Candidate):
        for bet in bets:
            if bet.match_id == match.match_id or same_fixture(
                match.sport, bet.home_team, bet.away_team, bet.kickoff, match.home_team, match.away_team, match.kickoff
            ):
                return bet
            # Sepak bola: taruhan pending atas pasangan yang sama di musim ini (laga dijadwal ulang).
            if (match.sport is Sport.SOCCER and bet.status == "pending" and bet.sport == match.sport.value
                    and slug(bet.home_team) == slug(match.home_team) and slug(bet.away_team) == slug(match.away_team)
                    and self._period(bet.league, match.sport, bet.kickoff)
                    == self._period(match.league, match.sport, match.kickoff)):
                return bet
        return None

    def _context(self, now: datetime | None = None) -> dict:
        account = self.account_row()
        equity = self.ledger.equity(account.id)
        return {
            "account": account,
            "state": self.ledger.day_state(account.id, now or self.now(), self.settings.app.timezone),
            "equity": equity,
            "available": equity - self.ledger.open_exposure(account.id),
            "bets": self._bets(account.id),
        }

    def view(self, match: Match, context: dict | None = None) -> dict:
        """Satu laga sesuai kontrak halaman web (evaluasi tidak dicatat)."""
        context = context or self._context()
        now = self.now()
        predicted = self.predict(match)
        found = self.current_odds(match.match_id)
        signals = self.ledger.news_for(match.match_id)
        latest = [s for s in (latest_signal(signals, team, now) for team in (match.home_team, match.away_team)) if s]
        mood = self.ledger.sentiment_for(match.match_id)

        model_probs = market_probs = odds = evaluation = None
        confidence = shift = None
        if predicted:
            prediction, _ = predicted
            model_probs, shift, _ = adjust_for_news(
                prediction.probs, match, signals, now, self.settings.news_adjustment
            )
            confidence = model_confidence(prediction, match.sport, self.settings.model)
        if found:
            quote, source = found
            market_probs = fair_probabilities(quote.prices(match.sport), self.settings.odds.margin_method)
            odds = {**quote.prices(match.sport), "source": source, "captured_at": _iso(quote.captured_at),
                    "bookmaker": quote.bookmaker}

        bet = self._existing_bet(context["bets"], match)
        if predicted and found and match.kickoff > now:
            candidates, reason = self.candidates_for(match)
            if candidates:
                decision = self.engine.decide(
                    candidates, replace(context["state"]), context["equity"], context["available"],
                    {match.match_id} if bet else (),
                )[0]
                evaluation = {k: getattr(decision, k) for k in
                              ("selection", "odds", "p_model", "edge", "stake", "action", "alasan")}
                evaluation["edges"] = {c.selection: c.edge for c in candidates}
            else:
                evaluation = {"selection": None, "odds": None, "p_model": None, "edge": None, "stake": 0.0,
                              "action": "skip", "alasan": reason, "edges": {}}

        return {
            "match_id": match.match_id, "league": match.league, "sport": match.sport.value,
            "kickoff": _iso(match.kickoff), "home": match.home_team, "away": match.away_team,
            "probabilities": {"model": model_probs, "market": market_probs},
            "confidence": confidence, "news_shift": shift,
            "news": [s.model_dump(mode="json", exclude={"match_id"}) for s in latest],
            "sentiment": mood and mood.model_dump(mode="json", exclude={"match_id"}),
            "odds": odds, "evaluation": evaluation,
            "bet": None if bet is None else {"id": bet.id, "selection": bet.selection, "odds": bet.odds,
                                             "stake": bet.stake, "status": bet.status,
                                             "source": source_of(bet)},
        }

    def upcoming_matches(self, league: str, days: float) -> list[Match]:
        now = self.now()
        end = now + timedelta(days=days)
        return [m for m in self.schedule(league) if not m.finished and now < m.kickoff <= end]

    def upcoming(self, league: str, days: float = 7) -> dict:
        self.league(league)
        error = self.sync_odds(league, days)
        data = self.history.load(league)
        notes = [note for note in (error, data.note) if note]
        if not data.matches:
            notes.insert(0, "Riwayat hasil belum dimuat. Klik \"Muat data liga\".")
        context = self._context()
        matches = [self.view(m, context) for m in self.upcoming_matches(league, days)]
        return {"league": league, "generated_at": _iso(self.now()), "note": " ".join(notes) or None,
                "matches": matches}

    # ================================================================ keputusan virtual
    def place_bets(self, match_ids: Iterable[str] = (), manual: Iterable[ManualPick] = ()) -> dict:
        """`match_ids` mengikuti keputusan model; `manual` memakai hasil dan jumlah pilihan pengguna."""
        chosen = [self._place_manual(pick) for pick in manual]
        candidates: list[Candidate] = []
        skipped: list[Decision] = []
        matches = [self.get_match(match_id) for match_id in dict.fromkeys(match_ids)]
        for match in matches:
            found, reason = self.candidates_for(match)
            if found:
                candidates += found
            else:
                skipped.append(Decision(
                    match_id=match.match_id, market=match.sport.market, alasan=reason, reason_code="data",
                    league=match.league, home_team=match.home_team, away_team=match.away_team,
                    kickoff=match.kickoff,
                ))
        self.ledger.upsert_matches(matches)
        gate = self.check_sentiment(candidates)
        decisions = chosen + (self.decide(gate["candidates"], record=True) if candidates else []) + skipped
        return {"decisions": [d.model_dump(mode="json") for d in decisions], "errors": gate["errors"],
                "account": self.account()}

    def check_sentiment(self, candidates: list[Candidate]) -> dict:
        """Validasi terakhir: nilai berita untuk laga yang sudah lolos semua saringan lain.

        Nilai yang masih segar dipakai ulang. Bila gagal, kandidatnya dikembalikan apa adanya dan laganya tetap bisa
        dipasang dengan catatan "belum dicek".
        """
        now, context = self.now(), self._context()
        bankroll, max_age = context["equity"], timedelta(hours=self.settings.news.cache_hours)
        groups: dict[str, list[Candidate]] = {}
        for c in candidates:
            if self.settings.sentiment.enabled and c.kickoff > now:
                groups.setdefault(c.match_id, []).append(c)
        found: dict[str, Sentiment] = {}
        checked, errors = 0, []
        for options in sorted(groups.values(), key=lambda g: g[0].kickoff):
            first = options[0]
            # Tanpa batas harian: taruhan lain bisa gugur dan memberi tempat.
            verdict, = self.engine.decide(options, DayState(context["state"].day, bankroll), bankroll, bankroll)
            passed = verdict.action == "bet" or verdict.reason_code == SENTIMENT
            if not passed or verdict.selection == "draw" or self._existing_bet(context["bets"], first):
                continue
            mood = self.ledger.sentiment_for(first.match_id)
            if mood is None or now - mood.as_of >= max_age:
                try:
                    mood = self.harness.get_sentiment(Match(
                        match_id=first.match_id, league=first.league, sport=first.sport, kickoff=first.kickoff,
                        home_team=first.home_team, away_team=first.away_team))
                except Exception as exc:
                    errors.append(f"sentimen berita tidak dicek: {exc}")
                    log.warning("sentimen gagal", extra={"match_id": first.match_id, "error": str(exc)})
                    break  # laga berikutnya memakai API yang sama
                self.ledger.add_sentiment(mood)
                checked += 1
            found[first.match_id] = mood
        return {"candidates": [c.model_copy(update={"sentiment": found.get(c.match_id, c.sentiment)})
                               for c in candidates],
                "checked": checked, "errors": errors}

    def _place_manual(self, pick: ManualPick) -> Decision:
        match = self.get_match(pick.match_id)

        def refuse(reason: str, code: str) -> Decision:
            return Decision(match_id=match.match_id, market=match.sport.market, selection=pick.selection,
                            alasan=reason, reason_code=code, league=match.league, home_team=match.home_team,
                            away_team=match.away_team, kickoff=match.kickoff)

        with self.ledger.exclusive():
            now = self.now()
            context = self._context(now)
            found = self.current_odds(match.match_id)
            if match.finished or match.kickoff <= now:
                return refuse("laga sudah dimulai", "started")
            if self._existing_bet(context["bets"], match):
                return refuse("sudah ada taruhan virtual untuk laga ini", "duplicate")
            if found is None:
                return refuse("belum ada odds", "data")
            if self.stale(found[0]):
                return refuse(f"odds sudah lebih dari {self.settings.odds.max_age_hours:g} jam; perbarui odds", "data")
            odds = found[0].prices(match.sport).get(pick.selection)
            if odds is None:
                return refuse("hasil ini tidak tersedia untuk laga tersebut", "data")
            model = next((c for c in self.candidates_for(match)[0] or () if c.selection == pick.selection), None)
            decision = self.engine.manual(match, pick.selection, odds, float(round(pick.stake)), context["state"],
                                          context["equity"], context["available"], model)
            self.ledger.upsert_matches([match])
            self.ledger.add_rows([self.ledger.decision_row(context["account"].id, decision, match.sport, now)])
        return decision

    def _with_server_kickoff(self, candidates: list[Candidate]) -> list[Candidate]:
        """Jadwal yang diketahui server lebih dipercaya daripada kickoff kiriman klien."""
        schedules: dict[str, list[Match]] = {}
        result = []
        for c in candidates:
            try:
                known = self.get_match(c.match_id)
            except KeyError:
                if c.league not in schedules:
                    schedules[c.league] = self.schedule(c.league)
                known = find_match(schedules[c.league], c.home_team, c.away_team, c.kickoff)
            result.append(c if known is None else c.model_copy(update={"kickoff": known.kickoff}))
        return result

    def decide(self, candidates: list[Candidate], record: bool = True) -> list[Decision]:
        """Terapkan aturan risiko. Laga yang sudah dimulai tidak pernah bisa dipasang."""
        unknown = sorted({c.league for c in candidates if c.league not in self.settings.leagues})
        if unknown:
            raise ValueError(f"liga tidak dikenal: {', '.join(unknown)}")

        def skip(c: Candidate, reason: str, code: str) -> Decision:
            return Decision(match_id=c.match_id, market=c.market, alasan=reason, reason_code=code,
                            league=c.league, home_team=c.home_team, away_team=c.away_team, kickoff=c.kickoff)

        # Satu penulis pada satu waktu (antarproses), agar batas risiko tidak bisa terlewati.
        with self.ledger.exclusive():
            now = self.now()  # satu waktu yang sama untuk seluruh keputusan
            candidates = self._with_server_kickoff(candidates)
            late = {c.match_id: c for c in candidates if c.kickoff <= now}
            unique: list[Candidate] = []
            duplicates: dict[str, Candidate] = {}
            seen: dict[str, Candidate] = {}
            for c in candidates:
                if c.match_id in late:
                    continue
                if c.match_id not in seen and any(
                    same_fixture(c.sport, o.home_team, o.away_team, o.kickoff, c.home_team, c.away_team, c.kickoff)
                    for o in seen.values()
                ):
                    duplicates[c.match_id] = c
                    continue
                seen.setdefault(c.match_id, c)
                unique.append(c)
            context = self._context(now)
            already = {
                c.match_id for c in unique
                if self._existing_bet(context["bets"], c)
            }
            decisions = self.engine.decide(
                unique, context["state"], context["equity"], context["available"], already
            )
            decisions += [skip(c, "laga sama sudah dinilai dengan id lain", "duplicate") for c in duplicates.values()]
            decisions += [skip(c, "laga sudah dimulai", "started") for c in late.values()]
            if record:
                sports = {c.match_id: c.sport for c in candidates}
                self.ledger.add_rows([
                    self.ledger.decision_row(context["account"].id, d, sports[d.match_id], now)
                    for d in decisions if d.reason_code != "duplicate"
                ])
        return decisions

    def _collect(self, league: str | None, days: float) -> tuple[list[Candidate], list[tuple[Match, str]], list[str]]:
        """(kandidat, laga yang tidak bisa dinilai + alasan, error sumber data)."""
        candidates: list[Candidate] = []
        unavailable: list[tuple[Match, str]] = []
        errors: list[str] = []
        for key in [league] if league else list(self.settings.leagues):
            self.league(key)
            error = self.sync_odds(key, days)
            if error:
                errors.append(error)
            for match in self.upcoming_matches(key, days):
                found, reason = self.candidates_for(match)
                if found:
                    self.ledger.upsert_matches([match])
                    candidates += found
                else:
                    unavailable.append((match, reason))
        return candidates, unavailable, errors

    def candidates(self, league: str | None = None, days: float = 1) -> dict:
        """Kandidat untuk Decision API (dipakai n8n)."""
        candidates, unavailable, errors = self._collect(league, days)
        return {"candidates": [c.model_dump(mode="json") for c in candidates],
                "skipped": [{"match_id": m.match_id, "reason": reason} for m, reason in unavailable],
                "errors": errors}

    # ================================================================ daftar pilihan (Excel)
    def picks(self, days: float = 2, record: bool = True) -> dict:
        """Daftar taruhan virtual untuk laga mendatang. `record=True` mencatatnya di ledger (paper trading)."""
        candidates, unavailable, errors = self._collect(None, days)
        if record:  # usulan saja tidak memakai API berbayar
            gate = self.check_sentiment(candidates)
            candidates, errors = gate["candidates"], errors + gate["errors"]
        decisions = self.decide(candidates, record=record) if candidates else []
        now = self.now()
        rows = [
            {"kickoff": b.kickoff, "league": b.league, "home": b.home_team, "away": b.away_team,
             "selection": b.selection, "odds": b.odds, "p_model": b.p_model, "edge": b.edge, "stake": b.stake,
             "status": "dicatat" if b.kickoff > now else "menunggu hasil", "alasan": b.reason}
            for b in self._bets(self.account_row().id) if b.status == "pending"
        ]
        if not record:
            rows += [
                {"kickoff": d.kickoff, "league": d.league, "home": d.home_team, "away": d.away_team,
                 "selection": d.selection, "odds": d.odds, "p_model": d.p_model, "edge": d.edge, "stake": d.stake,
                 "status": PROPOSED, "alasan": d.alasan}
                for d in decisions if d.action == "bet"
            ]
        skipped = [
            {"kickoff": d.kickoff, "league": d.league, "home": d.home_team, "away": d.away_team, "reason": d.alasan}
            for d in decisions if d.action == "skip" and d.reason_code != "duplicate"
        ] + [
            {"kickoff": m.kickoff, "league": m.league, "home": m.home_team, "away": m.away_team, "reason": reason}
            for m, reason in unavailable
        ]
        odds_needed = []
        for league in self.settings.leagues:
            for match in self.upcoming_matches(league, days):
                found = self.current_odds(match.match_id)
                if found is None or self.stale(found[0]):
                    self.ledger.upsert_matches([match])
                    odds_needed.append({"match_id": match.match_id, "kickoff": match.kickoff, "league": league,
                                        "sport": match.sport.value, "home": match.home_team,
                                        "away": match.away_team})
        missing = [data.note or f"Data {league} belum dimuat." for league in self.settings.leagues
                   if not (data := self.history.load(league)).matches]
        account = self.account()
        risk = self.settings.risk
        limits = (f"Batas: minimum Rp{risk.min_stake:,.0f} dan maksimum {risk.max_stake_pct:.0%} bankroll per taruhan, "
                  f"{risk.max_daily_exposure_pct:.0%} per hari, stop-loss harian {risk.daily_stop_loss_pct:.0%}.")
        champions = [self.champion(key) for key, cfg in self.settings.leagues.items() if cfg.cup]
        return {"rows": rows, "odds_needed": odds_needed, "skipped": skipped, "errors": errors,
                "champions": [c for c in champions if c["teams"]],
                "info": {"generated_at": now, "bankroll": account["bankroll"], "note": " ".join(missing) or None,
                         "limits": limits.replace(",", ".", 1)}}

    def export_picks(self, target, days: float = 2, record: bool = True) -> dict:
        """Tulis daftar pilihan ke `target` (path atau berkas biner)."""
        data = self.picks(days, record)
        write_picks_workbook(target, data["rows"], data["odds_needed"], data["skipped"], data["info"],
                             self.settings.app.timezone, data["champions"])
        return {"picks": len(data["rows"]), "total_stake": sum(r["stake"] for r in data["rows"]),
                "odds_needed": len(data["odds_needed"]), "skipped": len(data["skipped"]),
                "errors": data["errors"]}

    def picks_path(self) -> Path:
        local = self.now().astimezone(ZoneInfo(self.settings.app.timezone))
        return self.settings.data_path("picks", f"daftar-taruhan-virtual-{local:%Y%m%d-%H%M%S}.xlsx")

    def import_odds(self, path: str | Path) -> dict:
        """Baca odds yang diisi pada lembar "Isi Odds"."""
        imported, errors = 0, []
        for row in read_odds_sheet(path):
            try:
                self.set_odds(row["match_id"], row["home"], row["draw"], row["away"])
                imported += 1
            except (KeyError, ValueError, TypeError) as exc:
                errors.append(f"{row['match_id']}: {exc}")
        return {"imported": imported, "errors": errors}

    # ================================================================ juara turnamen
    def champion(self, league: str = "UCL", simulations: int = 20_000) -> dict:
        """Peluang tiap klub menjadi juara dan odds wajarnya (1 / peluang), dari simulasi sisa turnamen."""
        cfg = self.league(league)
        if not cfg.cup:
            raise ValueError("Prediksi juara hanya tersedia untuk Liga Champions.")
        now = self.now()
        data = self.history.load(league)
        year = season_start_year(cfg.sport, now)
        result = {"league": league, "name": cfg.name, "season": f"{year}/{(year + 1) % 100:02d}",
                  "generated_at": _iso(now), "simulations": simulations, "stage": "league", "stage_label": None,
                  "next_kickoff": None, "champion": None, "note": data.note, "teams": []}
        try:
            season = read_season(data.matches, year)
            model = self.model_for(league)
        except ValueError as exc:
            return {**result, "note": str(exc)}
        if model is None:
            return {**result, "note": f"Riwayat hasil {cfg.name} belum dimuat. Muat data liganya dulu."}
        key = (self._models[league][0], data.updated_at, simulations)
        cached = self._champions.get(league)
        if cached and cached[0] == key:
            return cached[1]
        stage, label = season.stage()
        ahead = [m.kickoff for m in season.league + season.knockout if not m.finished and m.kickoff > now]
        teams = [{**row, "history_matches": model.team_matches(row["team"])}
                 for row in forecast(model, season, simulations)]
        result.update(stage=stage, stage_label=label, next_kickoff=_iso(min(ahead, default=None)),
                      champion=season.champion, teams=teams)
        self._champions[league] = (key, result)
        log.info("prediksi juara", extra={"league": league, "stage": stage, "favorite": teams[0]["team"],
                                          "p_title": round(teams[0]["p_title"], 4)})
        return result

    # ================================================================ akun
    def account(self) -> dict:
        row = self.account_row()
        now = self.now()
        equity = self.ledger.equity(row.id)
        open_exposure = self.ledger.open_exposure(row.id)
        state = self.ledger.day_state(row.id, now, self.settings.app.timezone)
        bets = self.ledger.decisions(row.id, action="bet")
        sources = {name: [b for b in bets if source_of(b) == name] for name in ("model", MANUAL_BET)}
        return {
            "initial_bankroll": row.initial_bankroll,
            "bankroll": equity,
            "open_exposure": open_exposure,
            "available": equity - open_exposure,
            "today": {"date": state.day.isoformat(), "start_bankroll": state.start_bankroll,
                      "exposure": state.exposure, "realized_pnl": state.realized_pnl,
                      "stop_loss_active": state.stop_loss_active(self.settings.risk)},
            "summary": {**summarize_bets(bets),
                        "by_source": {name: summarize_bets(group) for name, group in sources.items()},
                        "vetoed": self._vetoed(row.id, bets)},
            "equity": self._times(equity_curve(row, bets), "t"),
            "bets": [self._bet_view(b) for b in reversed(bets)],
        }

    @staticmethod
    def _times(rows: list[dict], key: str) -> list[dict]:
        return [{**row, key: _iso(row[key])} for row in rows]

    def analytics(self) -> dict:
        """Kinerja dan seluruh riwayat taruhan tiap akun, yang aktif lebih dulu."""
        self.account_row()  # akun pertama dibuat bila belum ada
        zone = ZoneInfo(self.settings.app.timezone)
        accounts = []
        for row in self.ledger.accounts("paper"):
            bets = self.ledger.decisions(row.id, action="bet")
            if row.archived and not bets:
                continue
            report = account_report(row, bets, zone)
            accounts.append({**report, "created_at": _iso(row.created_at), "equity": self._times(report["equity"], "t"),
                             "vetoed": self._vetoed(row.id, bets),
                             "bets": [self._bet_view(b) for b in sorted(bets, key=lambda b: (b.kickoff, b.id), reverse=True)]})
        return {"generated_at": _iso(self.now()), "accounts": accounts}

    def _vetoed(self, account_id: int, bets: list[DecisionRow]) -> dict:
        """Taruhan model yang ditolak sentimen, dan hasilnya andai tetap dipasang dengan jumlah sama rata."""
        placed = {b.match_id for b in bets}
        latest = {d.match_id: d for d in self.ledger.decisions(account_id, reason_code=SENTIMENT)
                  if d.match_id not in placed}
        profits = []
        for d in latest.values():
            try:
                match = self.get_match(d.match_id)
            except KeyError:
                continue
            if match.finished:
                profits.append(d.odds - 1 if match.result == d.selection else -1.0)
        wins = sum(p > 0 for p in profits)
        return {"n_bets": len(latest), "wins": wins, "losses": len(profits) - wins,
                "pending": len(latest) - len(profits), "roi": sum(profits) / len(profits) if profits else None}

    @staticmethod
    def _bet_view(b: DecisionRow) -> dict:
        return {
            "id": b.id, "match_id": b.match_id, "decided_at": _iso(b.decided_at), "kickoff": _iso(b.kickoff),
            "league": b.league, "sport": b.sport, "home": b.home_team, "away": b.away_team,
            "selection": b.selection, "odds": b.odds, "closing_odds": b.closing_odds,
            "clv": clv_of(b),
            "p_model": b.p_model, "edge": b.edge, "stake": b.stake, "status": b.status,
            "score": None if b.home_score is None else f"{b.home_score}-{b.away_score}",
            "pnl": b.pnl, "alasan": b.reason, "source": source_of(b),
        }

    def reset_account(self, initial_bankroll: float) -> dict:
        if not initial_bankroll > 0:
            raise ValueError("Modal awal harus lebih dari 0.")
        self.ledger.reset_account(initial_bankroll, self.now())
        return self.account()

    # ================================================================ skor langsung
    def live(self) -> dict:
        """Skor berjalan untuk taruhan yang laganya sudah mulai. Hanya tampilan: ledger tidak berubah."""
        now = self.now()
        started = sorted((b for b in self._bets(self.account_row().id) if b.status == "pending" and b.kickoff <= now),
                         key=lambda b: (b.kickoff, b.id))
        scores, errors = self.live_scores.find(
            self._bet_match(b) for b in started if now - b.kickoff <= _LIVE_WINDOW)
        return {"generated_at": _iso(now), "refresh_seconds": REFRESH_SECONDS, "errors": errors,
                "bets": [self._live_view(b, scores.get(b.match_id), now) for b in started]}

    def _live_view(self, bet: DecisionRow, score: LiveScore | None, now: datetime) -> dict:
        state = live_state(self._bet_match(bet), score, now)
        if score is None and now - bet.kickoff > self.settings.backtest.duration(Sport(bet.sport)):
            state |= {"phase": "ended", "minute": None, "ends_at": None}
        won = pnl = None
        if score and score.regulation and score.phase != STOPPED and None not in (score.home, score.away):
            result = self._bet_match(bet, score.home, score.away).result
            if bet.sport == Sport.SOCCER.value or result != "draw":  # basket tidak bisa berakhir seri
                won = bet.selection == result
                pnl = round(bet.stake * (bet.odds - 1) if won else -bet.stake, 2)
        return {"bet_id": bet.id, "match_id": bet.match_id, **state, "ends_at": _iso(state["ends_at"]),
                "winning": won, "pnl_if_now": pnl, "as_of": _iso(score.at) if score else None}

    # ================================================================ skor & closing
    def _settle(self, bet_match: Match) -> list[dict]:
        rows = self.ledger.settle_match(bet_match, self.now())
        active = self.account_row().id
        return [
            {"bet_id": r.id, "match": f"{r.home_team} vs {r.away_team}",
             "score": f"{r.home_score}-{r.away_score}", "status": r.status, "pnl": r.pnl}
            for r in rows if r.account_id == active
        ]

    def _void_rescheduled(self, bets: list[DecisionRow]) -> list[dict]:
        """Sepak bola: bila laga dipindah melewati toleransi, taruhan dibatalkan (stake kembali)."""
        voided = []
        for bet in bets:
            if bet.sport != Sport.SOCCER.value or bet.league not in self.settings.leagues:
                continue
            same = [m for m in self.history.load(bet.league).matches
                    if slug(m.home_team) == slug(bet.home_team) and slug(m.away_team) == slug(bet.away_team)
                    and self._period(bet.league, m.sport, m.kickoff)
                    == self._period(bet.league, m.sport, bet.kickoff)]
            if not same or any(abs(m.kickoff - bet.kickoff) <= m.sport.fixture_tolerance for m in same):
                continue
            row = self.ledger.void_bet(bet.id, self.now(), f"laga dijadwal ulang ke {same[-1].kickoff:%d-%m-%Y}")
            if row:
                voided.append({"bet_id": row.id, "match": f"{row.home_team} vs {row.away_team}",
                               "score": "-", "status": "void", "pnl": 0.0})
        return voided

    def check_scores(self) -> dict:
        now = self.now()
        due = [b for b in self._bets(self.account_row().id) if b.status == "pending" and b.kickoff <= now]
        settled: list[dict] = []
        errors: list[str] = []
        for league in sorted({b.league for b in due}):
            if league not in self.settings.leagues:
                errors.append(f"{league}: liga tidak ada di config, isi skor manual.")
                continue
            bets = [b for b in due if b.league == league]
            results: list[Match] = []
            try:
                results = [m for m in self.history.refresh(league, strength=False).matches if m.finished]
            except (SourceError, KeyError, ValueError) as exc:
                errors.append(f"{league}: {exc}")
                results = [m for m in self.history.load(league).matches if m.finished]
            # The Odds API memakai kredit, jadi baru ditanya bila laganya memang sudah seharusnya selesai.
            if any(self._final_after_90(league, b) for b in bets
                   if b.kickoff + self.settings.backtest.duration(Sport(b.sport)) <= now
                   and not find_match(results, b.home_team, b.away_team, b.kickoff)):
                results += self._api_scores(league, errors)
            for bet in bets:
                found = find_match(results, bet.home_team, bet.away_team, bet.kickoff)
                if not found:
                    continue
                match = self._bet_match(bet, found.home_score, found.away_score)
                try:
                    settled += self._settle(match)
                except ValueError as exc:
                    errors.append(f"{bet.home_team} vs {bet.away_team}: {exc}")
        settled += self._void_rescheduled(
            [b for b in self._bets(self.account_row().id) if b.status == "pending"])
        account = self.account()
        return {"checked": len(due), "settled": settled, "still_pending": account["summary"]["pending"],
                "errors": errors, "account": account}

    def _final_after_90(self, league: str, match: Match | DecisionRow) -> bool:
        """Babak gugur piala bisa berlanjut ke perpanjangan waktu, dan The Odds API tidak memisahkan golnya."""
        return self._period(league, Sport(match.sport), match.kickoff) > 0

    @staticmethod
    def _bet_match(bet: DecisionRow, home_score=None, away_score=None) -> Match:
        return Match(match_id=bet.match_id, league=bet.league, sport=Sport(bet.sport), kickoff=bet.kickoff,
                     home_team=bet.home_team, away_team=bet.away_team,
                     home_score=home_score, away_score=away_score)

    def _api_scores(self, league: str, errors: list[str]) -> list[Match]:
        provider = self.provider(league)
        cfg = self.league(league)
        if not isinstance(provider, TheOddsApi):
            return []
        try:
            events = provider.scores(cfg.odds_api_key)
        except (SourceError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{league} (The Odds API): {exc}")
            return []
        matches = [m for e in events if self._final_after_90(
            league, m := make_match(league, cfg.sport, e.kickoff, e.home, e.away, e.home_score, e.away_score))]
        for match in matches:
            self.history.record_result(match)
        return matches

    def add_result(self, match_id: str, home_score: int, away_score: int) -> dict:
        bets = self._bets(self.account_row().id)
        bet = next((b for b in bets if b.match_id == match_id), None)
        match = self._bet_match(bet) if bet else self.get_match(match_id)
        if bet is None:  # taruhan bisa tercatat dengan id laga dari sumber lain
            bet = self._existing_bet(bets, match)
        if match.kickoff > self.now():
            raise ValueError("Laga belum dimulai.")
        if match.sport is Sport.BASKETBALL and home_score == away_score:
            raise ValueError("Skor basket tidak boleh seri.")
        # Validasi ulang agar skor negatif ditolak.
        match = Match.model_validate({**match.model_dump(), "home_score": home_score, "away_score": away_score})
        self.ledger.upsert_matches([match])
        if bet and bet.match_id != match.match_id:
            settled = self._settle(self._bet_match(bet, home_score, away_score))
        else:
            settled = self._settle(match)
        if match.league in self.settings.leagues:
            self.history.record_result(match)
        account = self.account()
        return {"checked": len(settled), "settled": settled, "still_pending": account["summary"]["pending"],
                "errors": [], "account": account}

    def closing_snapshot(self, window_minutes: float | None = None) -> dict:
        """Simpan odds terbaru sebagai closing untuk taruhan yang belum mulai."""
        now = self.now()
        pending = [b for b in self._bets(self.account_row().id) if b.status == "pending" and b.kickoff > now]
        if window_minutes is not None:
            pending = [b for b in pending if b.kickoff - now <= timedelta(minutes=window_minutes)]
        captured, errors = 0, []
        for league in sorted({b.league for b in pending}):
            provider = self.provider(league)
            if provider is None:
                errors.append(f"{league}: tidak ada sumber odds otomatis (isi ODDS_API_KEY atau closing manual).")
                continue
            cfg = self.league(league)
            try:
                events = provider.odds(cfg.odds_api_key or league, cfg.sport)
            except (SourceError, ValueError, KeyError, TypeError) as exc:
                errors.append(f"{league}: {exc}")
                continue
            for bet in [b for b in pending if b.league == league]:
                event = min(
                    (e for e in events if same_fixture(cfg.sport, e.home, e.away, e.kickoff,
                                                       bet.home_team, bet.away_team, bet.kickoff)),
                    key=lambda e: abs(e.kickoff - bet.kickoff), default=None,
                )
                if event is None or event.kickoff <= now:
                    errors.append(f"{bet.home_team} vs {bet.away_team}: odds tidak ditemukan.")
                    continue
                quote = OddsQuote(match_id=bet.match_id, bookmaker=event.bookmaker, kind="closing",
                                  captured_at=now, **event.prices)
                self.ledger.add_odds(quote, provider.name)
                captured += self.ledger.set_closing(quote, self.settings.odds.margin_method) > 0
        return {"captured": int(captured), "errors": errors}

    # ================================================================ berita
    @property
    def harness(self):
        if self._harness is None:
            from ..news.harness import NewsHarness

            self._harness = NewsHarness(self.settings, now=self.now)
        return self._harness

    def news_filter(self, match: Match) -> str | None:
        """Alasan News Agent TIDAK perlu dipanggil (hemat token), atau None bila perlu."""
        if match.finished or match.kickoff <= self.now():
            return "sudah dimulai"
        if self.league(match.league).fpl:
            return None  # data cedera terstruktur: 0 token
        predicted = self.predict(match)
        if predicted is None:
            return "model belum punya riwayat"
        prediction, _ = predicted
        if model_confidence(prediction, match.sport, self.settings.model) < self.settings.risk.min_confidence:
            return "keyakinan model di bawah minimum"
        found = self.current_odds(match.match_id)
        if found is None:
            return "belum ada odds"
        prices = found[0].prices(match.sport)
        if not could_clear_edge(prediction.probs, prices, self.settings.news_adjustment.max_shift,
                                self.settings.risk.min_edge, self.settings.risk.max_edge):
            return "berita tidak bisa mengubah keputusan: edge tetap di luar rentang"
        return None

    def news_targets(self, league: str | None = None, days: float = 1) -> dict:
        targets, skipped = [], []
        for key in [league] if league else list(self.settings.leagues):
            self.league(key)
            self.sync_odds(key, days)
            for match in self.upcoming_matches(key, days):
                reason = self.news_filter(match)
                if reason:
                    skipped.append({"match_id": match.match_id, "reason": reason})
                else:
                    targets.append(match)
        return {"matches": [m.model_dump(mode="json") for m in targets], "skipped": skipped}

    def store_news(self, signals: Iterable[NewsSignal]) -> int:
        signals = list(signals)
        self.ledger.add_news(signals)
        return len(signals)

    def refresh_news(self, match_ids: Iterable[str]) -> dict:
        total = {"signals": 0, "llm_calls": 0, "tokens_estimated": 0, "searches": 0, "skipped_low_edge": 0}
        errors: list[str] = []
        notes: dict[str, int] = {}
        candidates: list[Candidate] = []
        for match_id in dict.fromkeys(match_ids):
            match = self.get_match(match_id)
            reason = self.news_filter(match)
            if reason:
                total["skipped_low_edge"] += 1
                notes[reason] = notes.get(reason, 0) + 1
                continue
            result = self.harness.get_match_signals(match)
            self.ledger.upsert_matches([match])
            total["signals"] += self.store_news(result.signals)
            total["llm_calls"] += result.llm_calls
            total["tokens_estimated"] += result.tokens_estimated
            total["searches"] += result.searches
            errors += [e for e in result.errors if e not in errors]
            candidates += self.candidates_for(match)[0] or []
        gate = self.check_sentiment(candidates)
        return {**total, "sentiment_checks": gate["checked"], "errors": errors + gate["errors"],
                "notes": [f"{count} laga: {reason}" for reason, count in notes.items()]}

    # ================================================================ data & status
    def refresh_history(self, league: str) -> dict:
        self.league(league)
        data = self.history.refresh(league)
        return {"league": league, "matches": sum(m.finished for m in data.matches), "message": data.note}

    def start_refresh(self, league: str) -> dict:
        self.league(league)
        with self._refresh_lock:
            if self._refresh.get(league, {}).get("state") != "running":
                self._refresh[league] = {"state": "running", "message": None}
                threading.Thread(target=self._refresh_job, args=(league,), daemon=True).start()
        return {"state": "running"}

    def _refresh_job(self, league: str) -> None:
        try:
            result = self.refresh_history(league)
            self._refresh[league] = {"state": "idle", "message": result["message"]}
        except Exception as exc:  # dilaporkan ke halaman, bukan hilang di thread
            log.exception("refresh gagal", extra={"league": league})
            self._refresh[league] = {"state": "error", "message": str(exc)}

    def _history_info(self, league: str) -> dict:
        data = self.history.load(league)
        return {"matches": sum(m.finished for m in data.matches), "updated_at": _iso(data.updated_at),
                "note": data.note}

    def data_status(self) -> dict:
        leagues = {}
        for key in self.settings.leagues:
            info = self._history_info(key)
            job = self._refresh.get(key, {})
            leagues[key] = {"state": job.get("state", "idle"), "matches": info["matches"],
                            "updated_at": info["updated_at"], "message": job.get("message") or info["note"]}
        return {"leagues": leagues}

    def _automation(self) -> dict:
        """Jadwal harian n8n berikutnya (untuk hitung mundur di dashboard) dan apakah n8n sedang menyala."""
        local = self.now().astimezone(ZoneInfo(self.settings.app.timezone))
        hour, minute = map(int, self.settings.app.daily_run.split(":"))
        run = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if run <= local:
            run += timedelta(days=1)
        try:
            self.fetch(f"{os.getenv('N8N_URL') or 'http://127.0.0.1:5678'}/healthz", timeout=2.0)
            online = True
        except SourceError:
            online = False
        return {"daily_run": self.settings.app.daily_run, "next_run": _iso(run), "online": online}

    def status(self) -> dict:
        from ..news.harness import llm_status

        available, detail = llm_status(self.settings)
        news = self.settings.news
        gate = self.settings.sentiment
        risk = self.settings.risk
        return {
            "mode": "simulation",
            "currency": self.settings.app.currency,
            "timezone": self.settings.app.timezone,
            "initial_bankroll": self.settings.app.initial_bankroll,
            "automation": self._automation(),
            "leagues": [
                {"key": key, "name": cfg.name, "sport": cfg.sport.value, "market": cfg.sport.market,
                 "odds_source": "theoddsapi" if self.provider(key) else MANUAL,
                 "history": self._history_info(key)}
                for key, cfg in self.settings.leagues.items()
            ],
            "keys": {name: bool(Settings.secret(name))
                     for name in ("ODDS_API_KEY", "BALLDONTLIE_API_KEY", "APIFY_TOKEN")},
            "news": {"enabled": news.enabled, "provider": news.provider, "model": news.model,
                     "available": available, "detail": detail},
            "sentiment": {"enabled": gate.enabled, "model": gate.model, "max_gap": gate.max_gap,
                          "available": bool(Settings.secret("PERPLEXITY_API_KEY"))},
            "models": {"soccer": AVAILABLE[Sport.SOCCER], "basketball": AVAILABLE[Sport.BASKETBALL],
                       "default": {"soccer": self.settings.model.soccer,
                                   "basketball": self.settings.model.basketball}},
            "risk": {k: getattr(risk, k) for k in ("min_edge", "max_edge", "min_confidence", "kelly_fraction",
                                                   "max_stake_pct", "max_daily_exposure_pct",
                                                   "daily_stop_loss_pct", "min_stake", "stake_rounding")},
        }
