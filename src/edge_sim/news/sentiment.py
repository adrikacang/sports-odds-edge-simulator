"""Sentimen berita dua tim, dinilai model keputusan Perplexity (POST /v1/decisions).

Modelnya hanya ditanya "lebih kuat atau lebih lemah dari biasanya" untuk tiap tim, karena kekuatan dasarnya sudah
diketahui model skor. Odds, peluang, edge, dan stake tidak pernah dikirim ke sana; aturan menolak taruhan ada di
decision/engine.py.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ..common.schemas import Match
from .sources import Article, parse_results
from .trim import relevant_articles

MAX_ARTICLES = 10
LEVELS = [
    "Much weaker than usual: several key players are missing or rested, or the team is in crisis",
    "Weaker than usual: an important player is missing or doubtful, or morale is low",
    "As usual: no relevant news, or good and bad news cancel out",
    "Stronger than usual: important players return, or morale is high",
    "Much stronger than usual: key players return and everything points up",
]


class _Score(BaseModel):
    score: float = Field(ge=0, le=len(LEVELS) - 1, allow_inf_nan=False)


class _Answers(BaseModel):
    home: _Score
    away: _Score


def queries(match: Match, news_query: str) -> list[str]:
    """Satu permintaan pencarian boleh berisi sampai lima kata kunci dengan satu tarif."""
    return [f"{match.home_team} vs {match.away_team} preview",
            f"{match.home_team} {news_query}", f"{match.away_team} {news_query}"]


def pick_articles(found: dict, match: Match, now: datetime) -> list[Article]:
    return relevant_articles(parse_results(found), (match.home_team, match.away_team), now,
                             sport=match.sport.value, max_articles=MAX_ARTICLES, any_topic=True)


def request(match: Match, league_name: str, articles: list[Article]) -> tuple[dict, dict]:
    """(isi yang dinilai, pertanyaan) untuk /v1/decisions."""
    state = {"match": f"{match.home_team} vs {match.away_team}, {league_name}, {match.kickoff:%d %B %Y}",
             "news": [f"{a.published:%Y-%m-%d} {a.title}. {a.summary}" for a in articles]}
    questions = {
        side: {"type": "score", "criteria": LEVELS, "instructions": f"Going by the news, how strong is {team} for "
                                                                    "this match compared with its own usual level?"}
        for side, team in (("home", match.home_team), ("away", match.away_team))}
    return state, questions


def parse(reply: dict) -> tuple[float, float]:
    """Nilai (tuan rumah, tamu) dari -2 sampai +2. ValueError bila bentuk jawabannya tidak sesuai."""
    answers = _Answers.model_validate(reply.get("answers"))
    middle = (len(LEVELS) - 1) / 2
    return round(answers.home.score - middle, 2), round(answers.away.score - middle, 2)
