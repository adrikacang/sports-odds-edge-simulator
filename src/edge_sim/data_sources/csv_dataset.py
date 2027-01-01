"""Adapter CSV: matches.csv, odds.csv, dan news.csv (opsional) dalam satu folder.

matches.csv : match_id,league,sport,kickoff_utc,home_team,away_team,home_score,away_score
odds.csv    : match_id,bookmaker,kind,captured_at,home,draw,away      (kind: decision | closing)
news.csv    : match_id,team,absent_players,impact,confidence,sources,as_of   (pemisah daftar: ;)
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from ..common.schemas import Match, NewsSignal, OddsQuote


@dataclass
class Dataset:
    matches: list[Match]
    quotes: dict[str, list[OddsQuote]]
    signals: dict[str, list[NewsSignal]]

    def leagues(self) -> dict[str, dict]:
        summary: dict[str, dict] = {}
        for m in self.matches:
            item = summary.setdefault(m.league, {"key": m.league, "sport": m.sport.value, "matches": 0})
            item["matches"] += 1
        return summary


def _rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            yield number, {k: (v or "").strip() for k, v in row.items() if k}


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(";") if part.strip()]


def load_dataset(folder: str | Path) -> Dataset:
    folder = Path(folder)
    for name in ("matches.csv", "odds.csv"):
        if not (folder / name).is_file():
            raise FileNotFoundError(f"{folder / name} tidak ditemukan")

    current = None
    try:
        matches, seen = [], set()
        current = "matches.csv"
        for line, row in _rows(folder / "matches.csv"):
            match = Match(
                match_id=row["match_id"], league=row["league"], sport=row["sport"], kickoff=row["kickoff_utc"],
                home_team=row["home_team"], away_team=row["away_team"],
                home_score=row.get("home_score") or None, away_score=row.get("away_score") or None,
            )
            if match.match_id in seen:
                raise ValueError(f"match_id ganda: {match.match_id}")
            seen.add(match.match_id)
            matches.append(match)

        quotes: dict[str, list[OddsQuote]] = defaultdict(list)
        current = "odds.csv"
        for line, row in _rows(folder / "odds.csv"):
            quote = OddsQuote(
                match_id=row["match_id"], bookmaker=row.get("bookmaker") or "market",
                kind=row.get("kind") or "decision", captured_at=row["captured_at"],
                home=row["home"], draw=row.get("draw") or None, away=row["away"],
            )
            quotes[quote.match_id].append(quote)

        signals: dict[str, list[NewsSignal]] = defaultdict(list)
        if (folder / "news.csv").is_file():
            current = "news.csv"
            for line, row in _rows(folder / "news.csv"):
                signal = NewsSignal(
                    match_id=row["match_id"], team=row["team"],
                    absent_players=_split(row.get("absent_players", "")), impact=row["impact"],
                    confidence=row["confidence"], sources=_split(row.get("sources", "")),
                    as_of=row.get("as_of") or None,
                )
                signals[signal.match_id].append(signal)
    except KeyError as error:
        raise ValueError(f"{current}: kolom {error} tidak ada") from error
    except (ValidationError, ValueError) as error:
        raise ValueError(f"{current} baris {line}: {error}") from error
    return Dataset(matches, dict(quotes), dict(signals))


def write_dataset(folder: str | Path, dataset: Dataset) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    def stamp(value):
        return "" if value is None else value.strftime("%Y-%m-%dT%H:%M:%SZ")

    def blank(value):
        return "" if value is None else value

    with (folder / "matches.csv").open("w", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle)
        out.writerow("match_id,league,sport,kickoff_utc,home_team,away_team,home_score,away_score".split(","))
        for m in dataset.matches:
            out.writerow([m.match_id, m.league, m.sport.value, stamp(m.kickoff), m.home_team, m.away_team,
                          blank(m.home_score), blank(m.away_score)])
    with (folder / "odds.csv").open("w", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle)
        out.writerow("match_id,bookmaker,kind,captured_at,home,draw,away".split(","))
        for m in dataset.matches:
            for q in dataset.quotes.get(m.match_id, []):
                out.writerow([q.match_id, q.bookmaker, q.kind, stamp(q.captured_at), q.home, blank(q.draw), q.away])
    with (folder / "news.csv").open("w", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle)
        out.writerow("match_id,team,absent_players,impact,confidence,sources,as_of".split(","))
        for m in dataset.matches:
            for s in dataset.signals.get(m.match_id, []):
                out.writerow([s.match_id, s.team, ";".join(s.absent_players), s.impact, s.confidence,
                              ";".join(s.sources), stamp(s.as_of)])
