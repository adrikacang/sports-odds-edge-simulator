"""Pembantu test audit: service dengan folder data sementara, tanpa jaringan dan tanpa API key."""

from __future__ import annotations

from datetime import datetime, timezone

from edge_sim.common.config import load_settings
from edge_sim.common.schemas import Candidate, Sport
from edge_sim.data_sources.http import SourceError
from edge_sim.ledger.db import Ledger
from edge_sim.live.service import LiveService
from helpers import ROOT

NOW = datetime(2026, 9, 1, 5, 0, tzinfo=timezone.utc)  # 12:00 Asia/Jakarta


def no_network(url, **kwargs):
    raise SourceError("jaringan dimatikan di test")


def make_settings(tmp_path, monkeypatch):
    for name in ("ODDS_API_KEY", "APIFY_TOKEN", "BALLDONTLIE_API_KEY", "THESPORTSDB_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings(ROOT / "config.yaml")
    settings.app.data_dir = str(tmp_path / "data")
    # Modal di config.yaml boleh diganti pengguna; angka di test tetap.
    settings.app.initial_bankroll = 10_000_000
    settings.risk.min_stake, settings.risk.max_stake_pct = 10_000, 0.02
    settings.risk.max_daily_exposure_pct = 0.06
    settings.risk.max_edge = None
    return settings


def make_service(tmp_path, monkeypatch, clock: list[datetime]) -> LiveService:
    settings = make_settings(tmp_path, monkeypatch)
    ledger = Ledger(f"sqlite:///{(tmp_path / 'ledger.db').as_posix()}")
    return LiveService(settings, ledger=ledger, fetch=no_network, now=lambda: clock[0])


def cand(match_id, home, away, kickoff, *, league="EPL", sport=Sport.SOCCER, p=0.56, odds=2.0) -> Candidate:
    return Candidate(match_id=match_id, league=league, sport=sport, kickoff=kickoff, home_team=home,
                     away_team=away, selection="home", odds=odds, p_model=p, confidence=1.0)
