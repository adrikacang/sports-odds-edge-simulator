"""Server MCP (stdio): python -m edge_sim.news.mcp_server"""

from __future__ import annotations

from functools import lru_cache

from mcp.server.fastmcp import FastMCP

from ..common.logging import setup_logging
from ..common.schemas import Match
from .harness import NewsHarness, NewsRunResult, result_entry

mcp = FastMCP("edge-sim-news")


@lru_cache(maxsize=1)
def _harness() -> NewsHarness:
    return NewsHarness()


@mcp.tool()
def get_news_signal(match_id: str, league: str, home_team: str, away_team: str, kickoff: str) -> dict:
    """Sinyal ketersediaan pemain untuk satu pertandingan (simulasi). kickoff dalam ISO 8601."""
    try:
        harness = _harness()
        cfg = harness.settings.leagues.get(league)
        if cfg is None:
            raise ValueError(f"liga tidak dikenal di config: {league}")
        match = Match(match_id=match_id, league=league, sport=cfg.sport, kickoff=kickoff,
                      home_team=home_team, away_team=away_team)
    except Exception as exc:
        return result_entry(match_id, NewsRunResult(errors=[str(exc)]))
    return result_entry(match_id, harness.get_match_signals(match))


def main() -> None:
    settings = _harness().settings
    # stdout dipakai protokol MCP; log hanya ke stderr dan berkas.
    setup_logging(settings.app.log_level, settings.root / "logs")
    mcp.run()


if __name__ == "__main__":
    main()
