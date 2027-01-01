"""Batas risiko: maksimum per taruhan, eksposur harian, dan stop-loss harian."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from ..common.config import RiskCfg
from .kelly import stake_fraction


@dataclass
class DayState:
    day: date
    start_bankroll: float
    exposure: float = 0.0       # total stake yang dipasang hari ini
    realized_pnl: float = 0.0   # laba/rugi taruhan yang selesai hari ini

    def stop_loss_active(self, cfg: RiskCfg) -> bool:
        return self.realized_pnl <= -cfg.daily_stop_loss_pct * self.start_bankroll + 1e-9

    def remaining_exposure(self, cfg: RiskCfg) -> float:
        return max(0.0, cfg.max_daily_exposure_pct * self.start_bankroll - self.exposure)


def sizing_base(day: DayState, equity: float) -> float:
    """Acuan konservatif: tidak compounding naik dalam sehari, tetapi ikut turun setelah rugi."""
    return max(0.0, min(day.start_bankroll, equity))


def size_stake(
    p_model: float, odds: float, cfg: RiskCfg, day: DayState, equity: float, available: float
) -> tuple[float, str]:
    """Return (stake, kode). Kode: ok, no_edge, stop_loss, exposure, cash, stake."""
    fraction = stake_fraction(p_model, odds, cfg.kelly_fraction, cfg.max_stake_pct)
    if fraction <= 0:
        return 0.0, "no_edge"
    if day.stop_loss_active(cfg):
        return 0.0, "stop_loss"
    wanted = fraction * sizing_base(day, equity)
    room = day.remaining_exposure(cfg)
    limited = min(wanted, room, max(0.0, available))
    stake = math.floor(limited / cfg.stake_rounding + 1e-9) * cfg.stake_rounding
    smallest = max(cfg.min_stake, cfg.stake_rounding)
    if stake < smallest:
        if wanted >= smallest and room < smallest:
            return 0.0, "exposure"
        if wanted >= smallest and available < smallest:
            return 0.0, "cash"
        return 0.0, "stake"
    return float(stake), "ok"
