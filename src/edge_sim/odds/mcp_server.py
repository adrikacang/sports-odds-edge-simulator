"""MCP server #2 (stdio): python -m edge_sim.odds.mcp_server

Tool hanya membaca data dan menghitung secara deterministik; tidak ada tool untuk mencatat atau memasang taruhan.
"""

from __future__ import annotations

from functools import lru_cache

from mcp.server.fastmcp import FastMCP

from ..common.logging import setup_logging
from ..live.service import LiveService
from .service import evaluate

mcp = FastMCP("edge-sim-odds")


@lru_cache(maxsize=1)
def _service() -> LiveService:
    return LiveService()


@mcp.tool()
def get_odds(league: str, days: float = 7) -> dict:
    """Odds terbaru laga mendatang per kode liga di config.yaml (mis. EPL, LALIGA) beserta peluang tanpa margin."""
    return _service().odds_table(league, days)


@mcp.tool()
def compute_edge(odds: dict[str, float], p_model: dict[str, float] | None = None, method: str = "shin") -> dict:
    """Hapus margin bandar dan hitung edge = p_model x odds - 1 untuk tiap hasil (home/draw/away)."""
    if method not in ("shin", "proportional"):
        raise ValueError("method harus shin atau proportional")
    return evaluate(odds, p_model, method)


@mcp.tool()
def get_candidates(league: str, days: float = 1) -> dict:
    """Kandidat laga (probabilitas model + penyesuaian berita + odds) untuk Decision API."""
    return _service().candidates(league, days)


def main() -> None:
    settings = _service().settings
    # stdout dipakai protokol MCP; log hanya ke stderr dan berkas.
    setup_logging(settings.app.log_level, settings.root / "logs")
    mcp.run()


if __name__ == "__main__":
    main()
