"""Perlengkapan bersama untuk semua aplikasi FastAPI lokal (web, odds, decision)."""

from __future__ import annotations

import io
import os
import threading
from contextlib import asynccontextmanager
from typing import Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..data_sources.http import SourceError
from ..live.service import LiveService
from .logging import get_logger, setup_logging

log = get_logger("api")

DEFAULT_HOSTS = "127.0.0.1,localhost,testserver"


def lazy_service(service: LiveService | None = None) -> Callable[[], LiveService]:
    holder = {"service": service}
    lock = threading.Lock()

    def get() -> LiveService:
        with lock:
            if holder["service"] is None:
                holder["service"] = LiveService()
            return holder["service"]

    return get


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def add_local_guards(app: FastAPI) -> None:
    """Pengaman layanan lokal tanpa autentikasi: tolak Host asing dan perintah dari situs lain."""
    hosts = [h.strip() for h in os.getenv("EDGE_SIM_ALLOWED_HOSTS", DEFAULT_HOSTS).split(",") if h.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def same_origin_json_only(request: Request, call_next):
        # Cegah situs lain di browser mengirim perintah ke server lokal ini.
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Permintaan lintas-situs ditolak."}, status_code=403)
            if not request.headers.get("content-type", "").startswith("application/json"):
                return JSONResponse({"detail": "Content-Type harus application/json."}, status_code=415)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def picks_download(request: Request, service: LiveService, days: float) -> Response:
    """Unduhan Excel daftar taruhan virtual. Tidak mencatat taruhan apa pun."""
    # Ekspor ikut menyinkronkan odds (memakai kredit API), jadi tolak pemicu dari situs lain.
    if request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Permintaan lintas-situs ditolak."}, status_code=403)
    buffer = io.BytesIO()
    service.export_picks(buffer, days=min(max(days, 0.1), 7), record=False)
    return Response(buffer.getvalue(), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{service.picks_path().name}"'})


def create_base_app(title: str, get_service: Callable[[], LiveService]) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = get_service().settings
        setup_logging(settings.app.log_level, settings.root / "logs")
        yield

    app = FastAPI(title=title, lifespan=lifespan)
    add_local_guards(app)

    def error(status: int):
        async def handler(request: Request, exc: Exception):
            message = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
            log.warning("permintaan ditolak", extra={"path": request.url.path, "status": status, "error": message})
            return JSONResponse({"detail": str(message)}, status_code=status)

        return handler

    app.add_exception_handler(KeyError, error(404))
    app.add_exception_handler(ValueError, error(400))
    app.add_exception_handler(FileNotFoundError, error(404))
    app.add_exception_handler(SourceError, error(502))
    app.add_exception_handler(IntegrityError, error(409))

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mode": "simulation"}

    return app
