"""Aturan keputusan deterministik (tanpa LLM). Maksimal satu taruhan virtual per pertandingan."""

from __future__ import annotations

from collections import OrderedDict
from typing import Collection

from ..common.config import RiskCfg
from ..common.logging import get_logger
from ..common.schemas import Candidate, Decision, Match
from .kelly import kelly_fraction, stake_fraction
from .risk import DayState, size_stake, sizing_base

log = get_logger("decision")

MANUAL = "manual"  # reason_code taruhan pilihan pengguna
SENTIMENT = "sentiment"  # reason_code laga yang ditolak validasi terakhir


def _pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def _amount(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def news_against(pick: Candidate) -> float:
    """Seberapa jauh berita tim pilihan kita lebih buruk daripada berita lawannya. Negatif: berita mendukung."""
    lead = pick.sentiment.home - pick.sentiment.away
    return lead if pick.selection == "away" else -lead


class DecisionEngine:
    """`max_news_gap`: batas validasi sentimen (None = tidak dipakai). Aturan ini hanya bisa menolak taruhan."""

    def __init__(self, risk: RiskCfg, max_news_gap: float | None = None):
        self.risk = risk
        self.max_news_gap = max_news_gap

    def decide(
        self,
        candidates: Collection[Candidate],
        day: DayState,
        equity: float,
        available: float,
        already_bet: Collection[str] = (),
    ) -> list[Decision]:
        """Nilai semua laga. `day` diperbarui di tempat setiap kali taruhan diterima."""
        grouped: "OrderedDict[str, list[Candidate]]" = OrderedDict()
        for candidate in candidates:
            grouped.setdefault(candidate.match_id, []).append(candidate)
        order = sorted(grouped.values(), key=lambda g: (g[0].kickoff, -max(c.edge for c in g)))
        decisions = []
        for options in order:
            decision = self._decide_match(options, day, equity, available, already_bet)
            if decision.action == "bet":
                day.exposure += decision.stake
                available -= decision.stake
            decisions.append(decision)
            log.info(
                "keputusan",
                extra={
                    "match_id": decision.match_id,
                    "action": decision.action,
                    "reason_code": decision.reason_code,
                    "stake": decision.stake,
                    "edge": decision.edge,
                },
            )
        return decisions

    def _eligible(self, c: Candidate) -> bool:
        return (
            c.edge >= self.risk.min_edge - 1e-12
            and c.confidence >= self.risk.min_confidence - 1e-12
            and (self.risk.max_odds is None or c.odds <= self.risk.max_odds)
        )

    def manual(self, match: Match, selection: str, odds: float, stake: float, day: DayState, equity: float,
               available: float, model: Candidate | None = None) -> Decision:
        """Taruhan pilihan pengguna: aturan edge, confidence, dan Kelly dilewati; batas modal tetap berlaku."""
        risk = self.risk
        most, room = risk.max_stake_pct * sizing_base(day, equity), day.remaining_exposure(risk)
        if day.stop_loss_active(risk):
            code, reason = "stop_loss", f"stop-loss harian {_pct(risk.daily_stop_loss_pct, 0)} aktif"
        elif stake < risk.min_stake - 1e-9:
            code, reason = "stake", f"jumlah {_amount(stake)} di bawah minimum {_amount(risk.min_stake)} per taruhan"
        elif stake > most + 1e-9:
            code, reason = "max_stake", (f"jumlah {_amount(stake)} di atas maksimum {_pct(risk.max_stake_pct, 0)} modal "
                                         f"per taruhan ({_amount(most)})")
        elif stake > room + 1e-9:
            code, reason = "exposure", (f"jumlah {_amount(stake)} melebihi sisa batas harian "
                                        f"{_pct(risk.max_daily_exposure_pct, 0)} ({_amount(room)})")
        elif stake > available + 1e-9:
            code, reason = "cash", "bankroll tersedia tidak cukup"
        else:
            code, reason = MANUAL, "dipasang manual; " + (
                f"edge menurut model {model.edge * 100:+.1f}%" if model else "model belum bisa menilai laga ini")
        accepted = code == MANUAL
        details = {} if model is None else {
            k: getattr(model, k) for k in ("p_model", "p_model_base", "p_market", "edge", "confidence", "news_shift",
                                           "model")}
        decision = Decision(
            match_id=match.match_id, market=match.sport.market, selection=selection, odds=odds, league=match.league,
            home_team=match.home_team, away_team=match.away_team, kickoff=match.kickoff,
            stake=stake if accepted else 0.0, action="bet" if accepted else "skip", reason_code=code, alasan=reason,
            **details,
        )
        log.info("taruhan manual", extra={"match_id": match.match_id, "action": decision.action, "reason_code": code,
                                          "stake": decision.stake, "edge": decision.edge})
        return decision

    def _decide_match(
        self,
        options: list[Candidate],
        day: DayState,
        equity: float,
        available: float,
        already_bet: Collection[str],
    ) -> Decision:
        eligible = [c for c in options if self._eligible(c)]
        best = max(eligible or options, key=lambda c: c.edge)
        # Satu hasil yang terlalu bagus berarti model meleset di laga ini, jadi hasil lainnya pun tidak dipakai.
        top = max(options, key=lambda c: c.edge)
        suspicious = self.risk.max_edge is not None and top.edge > self.risk.max_edge + 1e-12
        if suspicious:
            best = top

        def result(action: str, code: str, reason: str, stake: float = 0.0) -> Decision:
            return Decision(
                match_id=best.match_id,
                market=best.market,
                selection=best.selection,
                odds=best.odds,
                p_model=best.p_model,
                p_model_base=best.p_model_base,
                p_market=best.p_market,
                edge=best.edge,
                confidence=best.confidence,
                news_shift=best.news_shift,
                model=best.model,
                league=best.league,
                home_team=best.home_team,
                away_team=best.away_team,
                kickoff=best.kickoff,
                stake=stake,
                action=action,
                reason_code=code,
                alasan=reason,
            )

        if best.match_id in already_bet:
            return result("skip", "duplicate", "sudah ada taruhan virtual untuk laga ini")
        if suspicious:
            market = "" if best.p_market is None else f", pasar {_pct(best.p_market)}"
            return result("skip", "max_edge", f"edge {_pct(best.edge)} di atas batas {_pct(self.risk.max_edge, 0)}, biasanya "
                                              f"tanda model keliru (peluang menurut model {_pct(best.p_model)}{market})")
        if not eligible:
            if best.edge < self.risk.min_edge:
                return result("skip", "edge", f"edge {_pct(best.edge)} di bawah minimum {_pct(self.risk.min_edge)}")
            if best.confidence < self.risk.min_confidence:
                return result(
                    "skip",
                    "confidence",
                    f"confidence {best.confidence:.2f} di bawah minimum {self.risk.min_confidence:.2f} "
                    "(riwayat tim belum cukup)",
                )
            return result("skip", "odds", f"odds {best.odds:.2f} di atas batas {self.risk.max_odds:.2f}")

        stake, code = size_stake(best.p_model, best.odds, self.risk, day, equity, available)
        if code == "stop_loss":
            return result(
                "skip",
                code,
                f"stop-loss harian aktif: rugi hari ini {_pct(-day.realized_pnl / day.start_bankroll)}",
            )
        if code == "exposure":
            return result("skip", code, f"batas eksposur harian {_pct(self.risk.max_daily_exposure_pct, 0)} tercapai")
        if code == "cash":
            return result("skip", code, "bankroll tersedia tidak cukup")
        if code != "ok":
            share = stake_fraction(best.p_model, best.odds, self.risk.kelly_fraction, self.risk.max_stake_pct)
            return result("skip", "stake", f"jumlah hitungan {_amount(share * sizing_base(day, equity))} di bawah "
                                           f"minimum {_amount(self.risk.min_stake)} per taruhan")

        # Pilihan seri tidak memihak tim mana pun, jadi tidak dinilai (ujinya di docs/validasi-data-asli.md).
        gated = self.max_news_gap is not None and best.selection != "draw"
        mood = best.sentiment if gated else None
        news = "" if mood is None else (f"sentimen berita {best.home_team} {mood.home:+.1f}, {best.away_team} "
                                        f"{mood.away:+.1f}" if mood.sources else "tidak ada berita untuk dinilai")
        if mood and news_against(best) >= self.max_news_gap - 1e-9:
            return result("skip", SENTIMENT, f"berita berlawanan dengan pilihan ini: {news} (skala -2 sampai +2)")

        full = kelly_fraction(best.p_model, best.odds)
        used = stake_fraction(best.p_model, best.odds, self.risk.kelly_fraction, self.risk.max_stake_pct)
        scaled = full * self.risk.kelly_fraction
        limit = _pct(self.risk.max_stake_pct, 0)
        cap = f", dipangkas ke maksimum {limit}" if scaled > self.risk.max_stake_pct + 1e-12 else f" (maksimum {limit})"
        notes = [
            f"edge {_pct(best.edge)} (minimum {_pct(self.risk.min_edge)})",
            f"confidence {best.confidence:.2f}",
            f"Kelly penuh {_pct(full)} x {self.risk.kelly_fraction:g} = {_pct(scaled, 2)}{cap}",
        ]
        if best.news_shift:
            notes.append(f"berita menggeser peluang tuan rumah {best.news_shift * 100:+.1f} poin persen")
        if day.remaining_exposure(self.risk) < used * day.start_bankroll:
            notes.append("stake dipangkas oleh batas eksposur harian")
        if gated:
            notes.append(news or "sentimen berita belum dicek")
        return result("bet", "ok", "; ".join(notes), stake)
