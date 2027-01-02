"""Merakit kandidat taruhan (virtual) dari odds, probabilitas model, dan sinyal berita."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from ..common.config import Settings
from ..common.schemas import Candidate, Match, NewsSignal, OddsQuote, Sentiment
from ..models.base import Prediction, model_confidence
from .margin import fair_probabilities
from .news_adjust import adjust_for_news


def build_candidates(
    match: Match,
    prediction: Prediction,
    quote: OddsQuote,
    signals: Iterable[NewsSignal],
    before: datetime | None,
    settings: Settings,
    model_name: str,
    sentiment: Sentiment | None = None,
) -> tuple[list[Candidate], dict[str, float], dict[str, float], float]:
    """Return (kandidat, p_model_akhir, p_pasar, pergeseran_berita)."""
    prices = quote.prices(match.sport)
    market = fair_probabilities(prices, settings.odds.margin_method)
    adjusted, shift, _ = adjust_for_news(prediction.probs, match, signals, before, settings.news_adjustment)
    confidence = model_confidence(prediction, match.sport, settings.model)
    candidates = [
        Candidate(
            match_id=match.match_id,
            league=match.league,
            sport=match.sport,
            kickoff=match.kickoff,
            home_team=match.home_team,
            away_team=match.away_team,
            selection=selection,
            odds=prices[selection],
            p_model=min(1.0, max(0.0, adjusted[selection])),
            p_model_base=min(1.0, max(0.0, prediction.probs[selection])),
            p_market=market[selection],
            confidence=confidence,
            news_shift=shift,
            sentiment=sentiment,
            model=model_name,
        )
        for selection in match.sport.selections
    ]
    return candidates, adjusted, market, shift


def could_clear_edge(
    base_probs: dict[str, float], prices: dict[str, float], max_shift: float, min_edge: float,
    max_edge: float | None = None,
) -> bool:
    """Saringan hemat token: adakah geseran berita yang masih bisa meloloskan laga ini?

    Bila edge terbaiknya tetap di luar rentang min_edge sampai max_edge untuk semua geseran yang mungkin,
    News Agent tidak perlu dipanggil.
    """
    sign = {"home": 1, "away": -1, "draw": 0}
    for step in range(-12, 13):
        shift = max_shift * step / 12
        top = max(min(1.0, max(0.0, base_probs[s] + sign[s] * shift)) * odds - 1.0 for s, odds in prices.items())
        if top >= min_edge and (max_edge is None or top <= max_edge):
            return True
    return False
