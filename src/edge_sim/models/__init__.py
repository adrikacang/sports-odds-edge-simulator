"""Pabrik model probabilitas."""

from __future__ import annotations

from ..common.config import ModelCfg
from ..common.schemas import Sport
from .base import Prediction, ProbabilityModel, model_confidence
from .elo import EloModel
from .logistic import LogisticModel
from .poisson import PoissonModel

AVAILABLE = {Sport.SOCCER: ["poisson", "elo", "logistic"], Sport.BASKETBALL: ["elo", "logistic"]}

__all__ = [
    "AVAILABLE",
    "Prediction",
    "ProbabilityModel",
    "build_model",
    "default_model",
    "model_confidence",
]


def default_model(sport: Sport, cfg: ModelCfg) -> str:
    return cfg.soccer if sport is Sport.SOCCER else cfg.basketball


def build_model(name: str, sport: Sport, cfg: ModelCfg) -> ProbabilityModel:
    if name not in AVAILABLE[sport]:
        raise ValueError(f"model '{name}' tidak tersedia untuk {sport.value}")
    elo_cfg = cfg.elo_soccer if sport is Sport.SOCCER else cfg.elo_basketball
    if name == "poisson":
        return PoissonModel(sport, cfg.poisson, cfg.history_days)
    if name == "elo":
        return EloModel(sport, elo_cfg, cfg.history_days)
    return LogisticModel(sport, cfg.logistic, elo_cfg, cfg.history_days)
