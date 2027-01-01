"""Decision API (TANPA LLM): uvicorn edge_sim.decision.api:app --port 8002

Aturan: edge 4% sampai 20% dan confidence >= 0.6; stake 0.25 x Kelly, maks 10% per taruhan, maks 20% eksposur
harian, stop-loss harian 5%. Keputusan hanya dicatat di ledger simulasi.
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel, Field

from ..common.api import create_base_app, lazy_service
from ..common.schemas import Candidate, Decision
from ..live.service import LiveService


class DecideRequest(BaseModel):
    candidates: list[Candidate] = Field(max_length=600)
    record: bool = True


class DecisionOut(BaseModel):
    match_id: str
    market: str
    selection: str | None
    odds: float | None
    p_model: float | None
    edge: float | None
    stake: float
    alasan: str
    action: str
    home_team: str
    away_team: str


def _out(decision: Decision) -> DecisionOut:
    return DecisionOut(**decision.model_dump(include=set(DecisionOut.model_fields)))


def create_app(service: LiveService | None = None) -> FastAPI:
    get = lazy_service(service)
    app = create_base_app("edge-sim decision API (simulasi)", get)

    @app.post("/decide")
    def decide(body: DecideRequest):
        decisions = get().decide(body.candidates, record=body.record)
        return {"decisions": [_out(d) for d in decisions], "bets": sum(d.action == "bet" for d in decisions)}

    @app.get("/account")
    def account():
        data = get().account()
        data["bets"] = data["bets"][:50]
        return data

    return app


app = create_app()
