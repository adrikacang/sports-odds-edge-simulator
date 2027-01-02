"""Halaman web lokal: simulasi historis, paper trading, dan cek skor. Kontrak: docs/web-api.md.

Jalankan: python -m edge_sim web   (atau uvicorn edge_sim.web.app:app --port 8000)
"""

from __future__ import annotations

import mimetypes
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from ..backtest.service import describe_datasets, run_dataset_backtest
from ..common.api import create_base_app, lazy_service, picks_download
from ..common.schemas import ManualPick
from ..evaluation.montecarlo import run_risk_simulation
from ..live.service import LiveService

STATIC = Path(__file__).parent / "static"
# Registry Windows kadang memetakan .js ke text/plain.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


class BacktestRequest(BaseModel):
    dataset: str = "sample"
    leagues: list[str] | None = None
    soccer_model: str | None = None
    basketball_model: str | None = None
    initial_bankroll: float | None = Field(None, gt=0)
    use_news: bool = True
    start_date: date | None = None
    end_date: date | None = None


class OddsRequest(BaseModel):
    match_id: str
    home: float = Field(gt=1, allow_inf_nan=False)
    draw: float | None = Field(None, gt=1, allow_inf_nan=False)
    away: float = Field(gt=1, allow_inf_nan=False)
    kind: Literal["decision", "closing"] = "decision"


class MatchIds(BaseModel):
    match_ids: list[str] = Field(min_length=1, max_length=100)


class PlaceRequest(BaseModel):
    match_ids: list[str] = Field(default_factory=list, max_length=100)  # ikuti keputusan model
    manual: list[ManualPick] = Field(default_factory=list, max_length=100)  # pilihan pengguna sendiri

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.match_ids and not self.manual:
            raise ValueError("pilih minimal satu laga")
        return self


class ResultRequest(BaseModel):
    match_id: str
    home_score: int = Field(ge=0, le=999)
    away_score: int = Field(ge=0, le=999)


class ResetRequest(BaseModel):
    initial_bankroll: float = Field(gt=0, le=1e13)


class LeagueRequest(BaseModel):
    league: str


class RiskSimRequest(BaseModel):
    odds: float = Field(2.1, ge=1.01, le=100)
    p_model: float = Field(0.52, ge=0.001, le=0.999)
    p_true: float = Field(0.47, ge=0.001, le=0.999)
    n_bets: int = Field(500, ge=10, le=5000)
    bets_per_day: int = Field(3, ge=1, le=20)
    initial_bankroll: float | None = Field(None, gt=0, le=1e13)  # None: modal awal di config.yaml
    paths: int = Field(2000, ge=100, le=5000)
    seed: int = Field(1, ge=0, le=2**31)

    @model_validator(mode="after")
    def _memory_limit(self):
        if self.paths * self.n_bets > 5_000_000:
            raise ValueError("paths x n_bets maksimal 5.000.000 (kurangi salah satu)")
        return self


def create_app(service: LiveService | None = None) -> FastAPI:
    get = lazy_service(service)
    app = create_base_app("Sports Odds Edge Simulator (simulasi)", get)

    @app.middleware("http")
    async def content_policy(request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'"
            )
        return response

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/api/status")
    def status():
        return {**get().status(), "datasets": describe_datasets(get().settings)}

    @app.post("/api/backtest")
    def backtest(body: BacktestRequest):
        return run_dataset_backtest(get().settings, **body.model_dump())

    @app.get("/api/matches")
    def matches(league: str, days: float = 7):
        return get().upcoming(league, min(max(days, 0.1), 30))

    @app.get("/api/champion")
    def champion(league: str = "UCL"):
        return get().champion(league)

    @app.post("/api/odds")
    def odds(body: OddsRequest):
        return {"ok": True, "match": get().set_odds(**body.model_dump())}

    @app.post("/api/bets")
    def bets(body: PlaceRequest):
        return get().place_bets(body.match_ids, body.manual)

    @app.get("/api/account")
    def account():
        return get().account()

    @app.get("/api/live")
    def live():
        return get().live()

    @app.get("/api/analytics")
    def analytics():
        return get().analytics()

    @app.post("/api/account/reset")
    def reset(body: ResetRequest):
        return get().reset_account(body.initial_bankroll)

    @app.post("/api/check-scores")
    def check_scores():
        return get().check_scores()

    @app.post("/api/results")
    def results(body: ResultRequest):
        return get().add_result(**body.model_dump())

    @app.post("/api/closing-snapshot")
    def closing_snapshot():
        return get().closing_snapshot()

    @app.post("/api/data/refresh", status_code=202)
    def data_refresh(body: LeagueRequest):
        return get().start_refresh(body.league)

    @app.get("/api/data/status")
    def data_status():
        return get().data_status()

    @app.post("/api/news/refresh")
    def news_refresh(body: MatchIds):
        return get().refresh_news(body.match_ids)

    @app.get("/api/picks.xlsx")
    def picks_excel(request: Request, days: float = 2):
        return picks_download(request, get(), days)

    @app.post("/api/risk-sim")
    def risk_sim(body: RiskSimRequest):
        settings = get().settings
        bankroll = body.initial_bankroll or settings.app.initial_bankroll
        return run_risk_simulation(settings.risk, **body.model_dump() | {"initial_bankroll": bankroll})

    return app


app = create_app()
