"""Impor data historis NYATA (hasil + odds) ke format data/datasets/<nama>/.

Sumber (bukan football-data.co.uk maupun salinannya):
- EPL, Championship, La Liga: "Beat The Bookie: Odds Series Football Dataset" (Kaunitz, Zhong, Kreiner),
  Kaggle, CC BY-SA 4.0
- NBA: flancast90/sportsbookreview-scraper, data/nba_archive_10Y.json, GitHub, lisensi MIT

Pakai:  python scripts/import_historical_odds.py            (file mentah sudah ada)
        python scripts/import_historical_odds.py --download (unduh yang belum ada, ~44 MB)
Penjelasan asumsi dan keterbatasan: docs/validasi-data-asli.md
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import shutil
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.common.schemas import Match, OddsQuote  # noqa: E402
from edge_sim.common.teams import make_match_id  # noqa: E402
from edge_sim.data_sources.csv_dataset import Dataset, write_dataset  # noqa: E402

RAW = ROOT / "data" / "datasets" / "_raw"
_KAGGLE = "https://www.kaggle.com/api/v1/datasets/download/austro/beat-the-bookie-worldwide-football-dataset"
SOURCES = {
    "btb_closing_odds.csv.gz": f"{_KAGGLE}/closing_odds.csv.gz",          # 19,5 MB
    "btb_odds_series.csv.gz": f"{_KAGGLE}/odds_series.csv.gz",            # 22,3 MB
    "btb_odds_series_matches.csv.gz": f"{_KAGGLE}/odds_series_matches.csv.gz",  # 1,1 MB
    "nba_archive_10Y.json": (
        "https://raw.githubusercontent.com/flancast90/sportsbookreview-scraper/main/data/nba_archive_10Y.json"
    ),  # 7,1 MB (sekitar 0,7 MB bila terkompresi)
}
FOOTBALL = {"EPL": "England: Premier League", "CHAMPIONSHIP": "England: Championship",
            "LALIGA": "Spain: Primera Division"}  # kode liga -> label di sumber
LEAD = timedelta(minutes=60)
MIN_BOOKS = 3
# Jam pada odds_series_matches cocok dengan waktu Eropa Tengah (12:45 UK tertulis 13:45). Ini inferensi.
SERIES_TZ = ZoneInfo("Europe/Berlin")

NBA_ALIASES = {"NewJersey": "Nets", "LA Clippers": "Clippers", "Golden State": "Warriors",
               "Oklahoma City": "Thunder"}


def download() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        target = RAW / name
        if target.is_file():
            continue
        headers = {"User-Agent": "edge-sim-research/0.1"}
        if name.endswith(".json"):
            headers["Accept-Encoding"] = "gzip"
        print(f"mengunduh {name} ...")
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=900) as response:
            stream = gzip.GzipFile(fileobj=response) if response.headers.get("Content-Encoding") == "gzip" else response
            part = target.with_suffix(target.suffix + ".part")
            with part.open("wb") as handle:
                shutil.copyfileobj(stream, handle)
            part.replace(target)


def american_to_decimal(line: float) -> float | None:
    """Moneyline Amerika ke odds desimal; nilai tidak sah (|ml| < 100, teks) -> None."""
    try:
        value = float(line)
    except (TypeError, ValueError):
        return None
    if abs(value) < 100:
        return None
    return round(1 + (value / 100 if value > 0 else 100 / -value), 4)


def overround(prices) -> float:
    return sum(1.0 / p for p in prices) - 1.0


def fix_nba_date(season: int, raw_date: float) -> datetime:
    """Arsip sumber memberi tahun 2019 pada laga "bubble" Agustus-Oktober 2020.

    Tanpa koreksi, hasil 2020 akan dianggap diketahui sejak 2019 (kebocoran data).
    Musim reguler 2019-20 baru mulai 22 Oktober 2019.
    """
    value = int(raw_date)
    year, month, day = value // 10000, value // 100 % 100, value % 100
    if season == 2019 and year == 2019 and (month in (8, 9) or (month == 10 and day < 22)):
        year = 2020
    return datetime(year, month, day, tzinfo=timezone.utc)


def snapshot(row: dict[str, str], hour_index: int) -> tuple[float, float, float] | None:
    """Median odds home/draw/away antar bandar pada satu kolom deret (71 = kickoff, 70 = kickoff-1 jam)."""
    prices = []
    for side in ("home", "draw", "away"):
        values = []
        for book in range(1, 33):
            text = row.get(f"{side}_b{book}_{hour_index}", "nan")
            if text and text != "nan" and float(text) > 1.0:
                values.append(float(text))
        if len(values) < MIN_BOOKS:
            return None
        prices.append(round(median(values), 4))
    return tuple(prices)


def _quote(match: Match, kind: str, book: str, prices) -> OddsQuote:
    captured = match.kickoff - LEAD if kind == "decision" else match.kickoff
    home, draw, away = prices if len(prices) == 3 else (prices[0], None, prices[1])
    return OddsQuote(match_id=match.match_id, bookmaker=book, kind=kind, captured_at=captured,
                     home=home, draw=draw, away=away)


def _football_match(league: str, kickoff: datetime, home: str, away: str, home_score, away_score) -> Match:
    return Match(match_id=make_match_id(league, kickoff, home, away), league=league, sport="soccer",
                 kickoff=kickoff, home_team=home, away_team=away,
                 home_score=int(home_score), away_score=int(away_score))


def football_closing(league: str) -> tuple[Dataset, dict]:
    """2005-2015: hanya closing odds (rata-rata antar bandar). Taruhan disimulasikan pada harga closing."""
    matches, quotes, dropped = [], {}, 0
    with gzip.open(RAW / "btb_closing_odds.csv.gz", "rt", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle):
            if row["league"] != FOOTBALL[league]:
                continue
            kickoff = datetime.fromisoformat(row["match_date"]).replace(hour=15, tzinfo=timezone.utc)
            match = _football_match(league, kickoff, row["home_team"], row["away_team"],
                                    row["home_score"], row["away_score"])
            matches.append(match)
            prices = tuple(float(row[f"avg_odds_{k}"]) for k in ("home_win", "draw", "away_win"))
            if min(prices) <= 1.0 or not 0.0 <= overround(prices) <= 0.15 or int(row["n_odds_draw"]) < MIN_BOOKS:
                dropped += 1  # tetap dipakai melatih model, tetapi tidak dinilai
                continue
            quotes[match.match_id] = [_quote(match, "decision", "rata-rata-closing", prices),
                                      _quote(match, "closing", "rata-rata-closing", prices)]
    matches.sort(key=lambda m: (m.kickoff, m.match_id))
    return Dataset(matches, quotes, {}), {"laga": len(matches), "dengan_odds": len(quotes), "odds_ditolak": dropped}


def epl_prematch(history: list[Match]) -> tuple[Dataset, dict]:
    """Sep 2015 - Feb 2016: odds median 1 jam sebelum kickoff (keputusan) dan saat kickoff (closing)."""
    with gzip.open(RAW / "btb_odds_series_matches.csv.gz", "rt", encoding="utf-8", errors="replace") as handle:
        reader = csv.reader(handle)
        head = [h.strip() for h in next(reader)]
        info = {}
        for raw in reader:
            row = dict(zip(head, (v.strip() for v in raw)))
            if row["league"] == FOOTBALL["EPL"]:
                info[row["match_id"]] = row
    series = {}
    with gzip.open(RAW / "btb_odds_series.csv.gz", "rt", encoding="utf-8", errors="replace") as handle:
        reader = csv.reader(handle)
        head = next(reader)
        for raw in reader:
            if raw[0] in info:
                series[raw[0]] = dict(zip(head, raw))
    matches, quotes, dropped = [], {}, 0
    for key, row in info.items():
        local = datetime.fromisoformat(row["match_datetime"]).replace(tzinfo=SERIES_TZ)
        home_score, away_score = row["score"].split(":")
        match = _football_match("EPL", local.astimezone(timezone.utc), row["home_team"], row["away_team"],
                                home_score, away_score)
        matches.append(match)
        prices = series.get(key)
        early, late = (snapshot(prices, 70), snapshot(prices, 71)) if prices else (None, None)
        if not early or not late or not all(0.0 <= overround(p) <= 0.15 for p in (early, late)):
            dropped += 1
            continue
        quotes[match.match_id] = [_quote(match, "decision", "median-T-1jam", early),
                                  _quote(match, "closing", "median-kickoff", late)]
    # Riwayat 2005-2015 ikut ditulis TANPA odds: hanya untuk melatih model.
    everything = sorted(history + matches, key=lambda m: (m.kickoff, m.match_id))
    stats = {"laga_2015_16": len(matches), "dengan_odds": len(quotes), "tanpa_odds": dropped,
             "laga_riwayat": len(history)}
    return Dataset(everything, quotes, {}), stats


def nba_closing() -> tuple[Dataset, dict]:
    """2011-12 s.d. 2021-22: hanya closing moneyline; jam tip-off tidak tersedia."""
    rows = json.loads((RAW / "nba_archive_10Y.json").read_text(encoding="utf-8"))
    matches, quotes, seen = [], {}, set()
    skipped = {"tim_kosong": 0, "seri": 0, "ganda": 0, "odds_ditolak": 0, "tanggal_dikoreksi": 0}
    for row in rows:
        home, away = (NBA_ALIASES.get(str(row[k]), str(row[k])) for k in ("home_team", "away_team"))
        if "0" in (home, away):  # laga penentu Final: nama tim kandang hilang di sumber
            skipped["tim_kosong"] += 1
            continue
        home_score, away_score = int(row["home_final"]), int(row["away_final"])
        if home_score == away_score:
            skipped["seri"] += 1
            continue
        day = fix_nba_date(row["season"], row["date"])
        if day.year != int(row["date"]) // 10000:
            skipped["tanggal_dikoreksi"] += 1
        kickoff = day + timedelta(days=1)  # 00:00 UTC hari berikutnya ~ malam waktu AS
        match_id = make_match_id("NBA", day, home, away)
        if match_id in seen:
            skipped["ganda"] += 1
            continue
        seen.add(match_id)
        match = Match(match_id=match_id, league="NBA", sport="basketball", kickoff=kickoff,
                      home_team=home, away_team=away, home_score=home_score, away_score=away_score)
        matches.append(match)
        prices = (american_to_decimal(row["home_close_ml"]), american_to_decimal(row["away_close_ml"]))
        if None in prices or not 0.0 <= overround(prices) <= 0.12:
            skipped["odds_ditolak"] += 1
            continue
        quotes[match.match_id] = [_quote(match, "decision", "sbr-closing", prices),
                                  _quote(match, "closing", "sbr-closing", prices)]
    matches.sort(key=lambda m: (m.kickoff, m.match_id))
    return Dataset(matches, quotes, {}), {"laga": len(matches), "dengan_odds": len(quotes), **skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--download", action="store_true", help="unduh file mentah yang belum ada")
    args = parser.parse_args()
    if args.download:
        download()
    missing = [name for name in SOURCES if not (RAW / name).is_file()]
    if missing:
        raise SystemExit(f"File mentah belum ada di {RAW}: {', '.join(missing)} (jalankan dengan --download)")
    closing, stats_closing = football_closing("EPL")
    built = {
        "epl_2005_2015_closing": (closing, stats_closing),
        "epl_2015_16_prematch": epl_prematch(closing.matches),
        "championship_2005_2015_closing": football_closing("CHAMPIONSHIP"),
        "laliga_2005_2015_closing": football_closing("LALIGA"),
        "nba_2011_2022_closing": nba_closing(),
    }
    for name, (dataset, stats) in built.items():
        write_dataset(ROOT / "data" / "datasets" / name, dataset)
        print(name, stats)


if __name__ == "__main__":
    main()
