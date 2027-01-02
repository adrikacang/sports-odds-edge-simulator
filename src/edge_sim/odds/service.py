"""Odds Service (dipakai n8n): uvicorn edge_sim.odds.service:app --port 8001

Semua angka (peluang tersirat, penghapusan margin, probabilitas model, penyesuaian berita, edge)
dihitung kode deterministik. Layanan ini tidak menempatkan taruhan.
"""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

from ..common.api import create_base_app, lazy_service, picks_download
from ..common.schemas import Candidate, NewsSignal
from ..live.service import LiveService
from .edge import edge as edge_value
from .margin import fair_probabilities


class EvaluateRequest(BaseModel):
    odds: dict[str, float] = Field(description="mis. {'home': 2.1, 'draw': 3.4, 'away': 3.6}")
    p_model: dict[str, float] | None = None
    method: Literal["shin", "proportional"] | None = None


class NewsResult(BaseModel):
    match_id: str
    signals: list[NewsSignal] = []


class StoreNewsRequest(BaseModel):
    results: list[NewsResult]


class SentimentRequest(BaseModel):
    candidates: list[Candidate] = Field(max_length=600)


class ClosingRequest(BaseModel):
    window_minutes: float | None = None


class RefreshRequest(BaseModel):
    league: str | None = None


class PicksRequest(BaseModel):
    days: float = Field(2, gt=0, le=7)
    record: bool = False


def evaluate(prices: dict[str, float], p_model: dict[str, float] | None, method: str) -> dict:
    if set(prices) not in ({"home", "away"}, {"home", "draw", "away"}):
        raise ValueError("odds harus berisi home, away (dan draw untuk sepak bola)")
    if any(v <= 1 for v in prices.values()):
        raise ValueError("odds desimal harus lebih besar dari 1")
    implied = {k: 1 / v for k, v in prices.items()}
    result = {"implied": implied, "margin": sum(implied.values()) - 1,
              "fair": fair_probabilities(prices, method)}
    if p_model:
        if set(p_model) != set(prices) or not all(0 <= v <= 1 for v in p_model.values()):
            raise ValueError("p_model harus punya kunci yang sama dengan odds dan bernilai 0..1")
        result["edge"] = {k: edge_value(p_model[k], prices[k]) for k in prices}
    return result


def create_app(service: LiveService | None = None) -> FastAPI:
    get = lazy_service(service)
    app = create_base_app("edge-sim odds service (simulasi)", get)

    @app.get("/odds")
    def odds(league: str, days: float = 7):
        return get().odds_table(league, days)

    @app.post("/evaluate")
    def evaluate_odds(body: EvaluateRequest):
        return evaluate(body.odds, body.p_model, body.method or get().settings.odds.margin_method)

    @app.get("/news-targets")
    def news_targets(league: str | None = None, days: float = 1):
        """Laga yang beritanya masih bisa mengubah keputusan (filter hemat token)."""
        return get().news_targets(league, days)

    @app.post("/news")
    def store_news(body: StoreNewsRequest):
        signals = [s for item in body.results for s in item.signals if s.match_id == item.match_id]
        return {"stored": get().store_news(signals)}

    @app.get("/candidates")
    def candidates(league: str | None = None, days: float = 1):
        return get().candidates(league, days)

    @app.post("/sentiment")
    def sentiment(body: SentimentRequest):
        """Validasi terakhir sebelum Decision API: kandidat yang sama, ditambah nilai sentimen beritanya."""
        return get().check_sentiment(body.candidates)

    @app.post("/closing-snapshot")
    def closing_snapshot(body: ClosingRequest):
        window = body.window_minutes
        if window is None:
            window = get().settings.odds.closing_window_minutes
        return get().closing_snapshot(window)

    @app.get("/picks.xlsx")
    def picks_excel(request: Request, days: float = 2):
        return picks_download(request, get(), days)

    @app.post("/picks")
    def write_picks(body: PicksRequest):
        """Tulis Excel ke data/picks (dipakai jadwal harian n8n)."""
        service = get()
        path = service.picks_path()
        summary = service.export_picks(path, days=body.days, record=body.record)
        shown = path.relative_to(service.settings.root) if path.is_relative_to(service.settings.root) else path
        return {"file": shown.as_posix(), **summary}

    @app.post("/settle")
    def settle():
        result = get().check_scores()
        result.pop("account")
        return result

    @app.post("/refresh")
    def refresh(body: RefreshRequest):
        results = []
        for league in [body.league] if body.league else list(get().settings.leagues):
            try:
                results.append(get().refresh_history(league))
            except KeyError:
                raise
            except Exception as exc:  # satu sumber gagal tidak menghentikan liga lain
                results.append({"league": league, "error": str(exc)})
        return {"results": results}

    return app


app = create_app()
