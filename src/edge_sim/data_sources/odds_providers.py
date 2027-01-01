"""Adapter odds live yang legal: The Odds API (resmi) dan Apify actor (generik, dipilih pengguna).

Adapter hanya MEMBACA odds dan skor. Tidak ada fungsi untuk memasang taruhan.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Any

from ..common.config import ApifyActorCfg
from ..common.logging import get_logger
from ..common.schemas import Sport, to_utc
from ..common.teams import canonical_team
from ..odds.margin import plausible
from .http import Fetch, SourceError, http_fetch

log = get_logger("data.odds")

ODDS_API = "https://api.the-odds-api.com/v4/sports/{sport}/{path}"
APIFY_API = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"


@dataclass
class OddsEvent:
    home: str
    away: str
    kickoff: datetime
    prices: dict[str, float]  # home/draw/away
    bookmaker: str


@dataclass
class ScoreEvent:
    home: str
    away: str
    kickoff: datetime
    home_score: int
    away_score: int


def _stamp(value: str) -> datetime:
    return to_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))


class TheOddsApi:
    name = "theoddsapi"

    def __init__(self, api_key: str, regions: str = "eu", price_rule: str = "median", fetch: Fetch | None = None):
        self.api_key = api_key
        self.regions = regions
        self.price_rule = price_rule
        self.fetch = fetch or http_fetch
        self.credits_remaining: str | None = None

    def _get(self, sport_key: str, path: str, **params) -> list[dict]:
        reply = self.fetch(ODDS_API.format(sport=sport_key, path=path), params={"apiKey": self.api_key, **params})
        self.credits_remaining = reply.headers.get("x-requests-remaining", self.credits_remaining)
        log.info("the odds api", extra={"sport": sport_key, "path": path, "credits_remaining": self.credits_remaining})
        return json.loads(reply.text)

    def odds(self, sport_key: str, sport: Sport) -> list[OddsEvent]:
        events = []
        for item in self._get(sport_key, "odds", regions=self.regions, markets="h2h", oddsFormat="decimal"):
            home, away = item["home_team"], item["away_team"]
            collected: dict[str, list[float]] = {k: [] for k in sport.selections}
            for book in item.get("bookmakers", []):
                for market in book.get("markets", []):
                    if market.get("key") != "h2h":
                        continue
                    prices = {}
                    for outcome in market.get("outcomes", []):
                        key = "home" if outcome["name"] == home else "away" if outcome["name"] == away else "draw"
                        prices[key] = float(outcome["price"])
                    if set(prices) >= set(sport.selections) and all(prices[k] > 1 for k in sport.selections):
                        for k in sport.selections:
                            collected[k].append(prices[k])
            count = len(collected["home"])
            if not count:
                continue
            pick = max if self.price_rule == "best" else median
            events.append(OddsEvent(
                home=canonical_team(home, sport.value), away=canonical_team(away, sport.value),
                kickoff=_stamp(item["commence_time"]),
                prices={k: round(pick(v), 3) for k, v in collected.items()},
                bookmaker=f"{self.price_rule}-{count}-bandar",
            ))
        return events

    def scores(self, sport_key: str, days_from: int = 3) -> list[ScoreEvent]:
        results = []
        for item in self._get(sport_key, "scores", daysFrom=max(1, min(3, days_from))):
            if not item.get("completed") or not item.get("scores"):
                continue
            by_name = {s["name"]: s["score"] for s in item["scores"]}
            try:
                results.append(ScoreEvent(
                    home=canonical_team(item["home_team"]), away=canonical_team(item["away_team"]),
                    kickoff=_stamp(item["commence_time"]),
                    home_score=int(by_name[item["home_team"]]), away_score=int(by_name[item["away_team"]]),
                ))
            except (KeyError, ValueError, TypeError):
                continue
        return results


def _dig(item: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(item, list):
            item = item[int(part)]
        else:
            item = item[part]
    return item


def _decimal(value: Any, odds_format: str) -> float:
    """Odds desimal. Format Amerika: +145 menjadi 2,45 dan -175 menjadi 1,571."""
    if odds_format == "decimal":
        return float(value)
    price = 100.0 if str(value).strip().upper() in {"EVEN", "EV"} else float(value)
    if abs(price) < 100:
        raise ValueError("odds Amerika harus -100 ke bawah atau +100 ke atas")
    return 1 + (price / 100 if price > 0 else 100 / -price)


class ApifyOdds:
    """Jalankan satu actor Apify dan petakan hasilnya lewat `fields` di config (mis. `odds.home`)."""

    name = "apify"

    def __init__(self, token: str, actor: ApifyActorCfg, fetch: Fetch | None = None):
        self.token = token
        self.actor = actor
        self.fetch = fetch or http_fetch

    def odds(self, sport_key: str, sport: Sport) -> list[OddsEvent]:
        url = APIFY_API.format(actor=self.actor.actor.replace("/", "~"))
        reply = self.fetch(url, headers={"Authorization": f"Bearer {self.token}"}, json_body=self.actor.input)
        items = json.loads(reply.text)
        if not isinstance(items, list):
            raise SourceError("actor Apify tidak mengembalikan daftar item")
        fields = self.actor.fields
        paths = {"home": fields.home_odds, "draw": fields.draw_odds, "away": fields.away_odds}
        events, bad = [], 0
        for item in items:
            try:
                prices = {k: _decimal(_dig(item, paths[k]), self.actor.odds_format) for k in sport.selections}
                if not plausible(list(prices.values())):  # mis. +150 (Amerika) terbaca sebagai desimal 150
                    raise ValueError("odds tidak wajar")
                events.append(OddsEvent(
                    home=canonical_team(str(_dig(item, fields.home_team)), sport.value),
                    away=canonical_team(str(_dig(item, fields.away_team)), sport.value),
                    kickoff=_stamp(_dig(item, fields.kickoff)),
                    prices=prices, bookmaker="apify",
                ))
            except (KeyError, IndexError, ValueError, TypeError):
                bad += 1
        if items and not events:
            raise SourceError("tidak satu pun item Apify cocok dengan `fields` atau `odds_format` di odds.apify (config.yaml)")
        if bad:
            log.warning("item apify dilewati", extra={"bad": bad, "ok": len(events)})
        return events
