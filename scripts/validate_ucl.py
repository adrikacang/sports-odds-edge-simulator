"""Uji model Liga Champions pada laga nyata 2007-2015 melawan odds penutupan (walk-forward).

Sumber: data/datasets/_raw/btb_closing_odds.csv.gz (lihat docs/validasi-data-asli.md untuk asal dan lisensi).
Setiap tanggal laga diprediksi dengan model yang hanya dilatih pada laga sebelum tanggal itu.

    python scripts/validate_ucl.py                 # nilai setelan di config.yaml
    python scripts/validate_ucl.py --tune          # bandingkan beberapa setelan pada musim 2007-2010 saja
"""

from __future__ import annotations

import argparse
import csv
import gzip
import html
import itertools
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.common.config import CrossLeagueCfg, load_settings  # noqa: E402
from edge_sim.common.schemas import Match, Sport  # noqa: E402
from edge_sim.evaluation.metrics import brier, calibration, log_loss  # noqa: E402
from edge_sim.models.cross_league import CrossLeagueModel  # noqa: E402
from edge_sim.models.elo import EloModel  # noqa: E402
from edge_sim.models.poisson import PoissonModel  # noqa: E402
from edge_sim.odds.margin import fair_probabilities  # noqa: E402

RAW = ROOT / "data" / "datasets" / "_raw" / "btb_closing_odds.csv.gz"
DOMESTIC = {  # liga yang juga dipakai saat aplikasi berjalan
    "England: Premier League", "Spain: Primera Division", "Germany: Bundesliga", "Italy: Serie A",
    "France: Ligue 1", "Portugal: Primeira Liga", "Netherlands: Eredivisie", "Belgium: Jupiler League",
    "Turkey: Super Lig",
}
EUROPE = {"Europe: Champions League": "UCL", "Europe: Europa League": "UEL", "Europe: UEFA Cup": "UEL"}
SELECTIONS = ("home", "draw", "away")


def load() -> tuple[list[Match], dict[str, dict[str, float]], dict[str, str]]:
    matches, prices = [], {}
    seen: dict[str, Counter] = defaultdict(Counter)
    with gzip.open(RAW, "rt", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle):
            league = html.unescape(row["league"])
            country = league.split(":")[0]
            if league not in EUROPE and country not in {"Europe", "World"}:
                for team in (row["home_team"], row["away_team"]):
                    seen[team][country] += 1
            if league not in DOMESTIC and league not in EUROPE:
                continue
            try:
                match = Match(
                    match_id=row["match_id"], league=EUROPE.get(league, country), sport="soccer",
                    kickoff=datetime.fromisoformat(row["match_date"]).replace(hour=19, tzinfo=timezone.utc),
                    home_team=row["home_team"], away_team=row["away_team"],
                    home_score=int(float(row["home_score"])), away_score=int(float(row["away_score"])),
                )
                odds = {k: float(row[f"avg_odds_{name}"])
                        for k, name in (("home", "home_win"), ("draw", "draw"), ("away", "away_win"))}
            except ValueError:
                continue
            matches.append(match)
            if min(odds.values()) > 1:
                prices[match.match_id] = odds
    matches.sort(key=lambda m: (m.kickoff, m.match_id))
    return matches, prices, {team: count.most_common(1)[0][0] for team, count in seen.items()}


def season(moment: datetime) -> int:
    return moment.year if moment.month >= 7 else moment.year - 1


def target_matches(matches: list[Match], prices: dict, seasons: set[int]) -> list[Match]:
    """Babak utama (September-Mei); kualifikasi musim panas tidak dinilai."""
    return [m for m in matches if m.league == "UCL" and m.match_id in prices and season(m.kickoff) in seasons
            and ((9, 10) <= (m.kickoff.month, m.kickoff.day) or (m.kickoff.month, m.kickoff.day) <= (6, 10))]


def build(kind: str, cfg: CrossLeagueCfg, countries: dict[str, str], history_days: int, settings):
    if kind == "antarliga":
        return CrossLeagueModel(cfg, countries, {"UCL", "UEL"}, history_days)
    if kind == "poisson":  # model liga domestik apa adanya, semua liga dicampur
        return PoissonModel(Sport.SOCCER, settings.model.poisson, history_days)
    return EloModel(Sport.SOCCER, settings.model.elo_soccer, history_days)


def predict_all(kind: str, cfg: CrossLeagueCfg, seasons: set[int], data, history_days: int = 900) -> list[tuple]:
    matches, prices, countries = data
    settings = load_settings()
    by_day: dict[datetime, list[Match]] = defaultdict(list)
    for match in target_matches(matches, prices, seasons):
        by_day[match.kickoff].append(match)
    kickoffs = np.array([m.kickoff.timestamp() for m in matches])
    rows = []
    for day, todays in sorted(by_day.items()):
        cutoff = day - timedelta(hours=19)  # pukul 00:00 pada tanggal laga
        first = np.searchsorted(kickoffs, (cutoff - timedelta(days=history_days)).timestamp())
        last = np.searchsorted(kickoffs, cutoff.timestamp())
        model = build(kind, cfg, countries, history_days, settings)
        model.fit(matches[first:last], cutoff)
        for match in todays:
            p = model.predict(match.home_team, match.away_team, match.kickoff)
            rows.append((match, p.probs, fair_probabilities(prices[match.match_id], "shin"),
                         prices[match.match_id], min(p.home_matches, p.away_matches)))
    return rows


def score(rows: list[tuple]) -> dict:
    outcomes = [m.result for m, *_ in rows]
    model, market = [r[1] for r in rows], [r[2] for r in rows]
    base = Counter(outcomes)
    flat = {k: base[k] / len(rows) for k in SELECTIONS}
    gaps = [abs(a[k] - b[k]) for a, b in zip(model, market) for k in SELECTIONS]
    return {"laga": len(rows), "log_loss_model": log_loss(model, outcomes), "log_loss_pasar": log_loss(market, outcomes),
            "log_loss_rata2": log_loss([flat] * len(rows), outcomes), "brier_model": brier(model, outcomes),
            "brier_pasar": brier(market, outcomes), "beda_ke_pasar": float(np.mean(gaps))}


def betting(rows: list[tuple], min_edge: float = 0.04, min_matches: int = 12) -> dict:
    """Taruhan datar 1 unit pada pilihan edge tertinggi, aturan edge dan confidence sama seperti Decision API."""
    profit = []
    for match, probs, _, odds, count in rows:
        if count < min_matches:
            continue
        pick = max(SELECTIONS, key=lambda k: probs[k] * odds[k])
        if probs[pick] * odds[pick] - 1 >= min_edge:
            profit.append(odds[pick] - 1 if match.result == pick else -1.0)
    if not profit:
        return {"taruhan": 0}
    array = np.array(profit)
    return {"taruhan": len(array), "roi": float(array.mean()), "galat_baku": float(array.std(ddof=1) / np.sqrt(len(array)))}


_DATA = None


def _init() -> None:
    global _DATA
    _DATA = load()


def _job(args: tuple) -> dict:
    kind, changes, seasons = args
    rows = predict_all(kind, CrossLeagueCfg(**changes), set(seasons), _DATA)
    return {"model": kind, **changes, **score(rows), **betting(rows)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tune", action="store_true")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.tune:
        seasons = range(2007, 2011)
        grid = [dict(half_life_days=h, team_sd=t, country_sd=c, european_weight=e)
                for h, t, c, e in itertools.product((200, 400, 800), (0.2, 0.3), (0.15, 0.3, 0.6), (1.0, 2.0))]
        jobs = [("antarliga", g, seasons) for g in grid] + [("poisson", {}, seasons), ("elo", {}, seasons)]
    else:
        cfg = load_settings().model.cross_league.model_dump()
        jobs = [(kind, cfg if kind == "antarliga" else {}, years)
                for years in (range(2007, 2011), range(2011, 2015), range(2007, 2015))  # penyetelan, uji, gabungan
                for kind in ("antarliga", "poisson", "elo")]
    with ProcessPoolExecutor(args.workers, initializer=_init) as pool:
        results = list(pool.map(_job, jobs))
    for (_, _, years), row in zip(jobs, results):
        row["musim"] = f"{years[0]}-{years[-1] + 1}"
    if args.tune:
        results.sort(key=lambda r: r["log_loss_model"])
    for row in results:
        print(json.dumps({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
