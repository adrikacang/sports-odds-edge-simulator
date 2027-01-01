"""Aturan keputusan deterministik (tanpa LLM). Maksimal satu taruhan virtual per pertandingan."""

from __future__ import annotations

from collections import OrderedDict
from typing import Collection

from ..common.config import RiskCfg
from ..common.logging import get_logger
from ..common.schemas import Candidate, Decision
from .kelly import kelly_fraction, stake_fraction
from .risk import DayState, size_stake

log = get_logger("decision")


def _pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


class DecisionEngine:
    def __init__(self, risk: RiskCfg):
        self.risk = risk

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
            minimum = f"{self.risk.min_stake:,.0f}".replace(",", ".")
            return result("skip", "stake", f"jumlah hitungan di bawah minimum {minimum} per taruhan")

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
        return result("bet", "ok", "; ".join(notes), stake)
