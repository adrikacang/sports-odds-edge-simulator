"""REST News Agent: uvicorn edge_sim.news.api:app"""

from __future__ import annotations

import os
from functools import lru_cache

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..common.schemas import Match
from .harness import NewsHarness, llm_status, result_entry

app = FastAPI(title="edge-sim news agent (simulasi)")
# Tolak Host asing (cegah DNS rebinding dari browser); nama layanan Docker ditambah lewat env.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[h.strip() for h in os.getenv("EDGE_SIM_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",")
                   if h.strip()],
)


@lru_cache(maxsize=1)
def get_harness() -> NewsHarness:
    return NewsHarness()


class SignalsRequest(BaseModel):
    matches: list[Match]
    force: bool = False


@app.get("/health")
def health(harness: NewsHarness = Depends(get_harness)) -> dict:
    available, detail = llm_status(harness.settings)
    return {"status": "ok", "llm": {"available": available, "detail": detail}}


@app.post("/signals")
def signals(request: SignalsRequest, harness: NewsHarness = Depends(get_harness)) -> dict:
    return {
        "results": [
            result_entry(m.match_id, harness.get_match_signals(m, force=request.force))
            for m in request.matches
        ]
    }
