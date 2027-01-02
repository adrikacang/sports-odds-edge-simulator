"""Apakah sentimen berita tahu sesuatu yang tidak diketahui model skor? Diuji pada laga yang sudah selesai.

    python scripts/validate_sentiment.py --from 2026-12-01 --to 2026-12-31

Tanpa bocoran hasil: model hanya dilatih dengan laga sebelum hari pertandingan, dan artikelnya harus terbit SERTA
terakhir diperbarui paling lambat sehari sebelumnya. Perlu PERPLEXITY_API_KEY, sekitar $0,001 per laga; jawabannya
disimpan di data/datasets/_analysis/sentiment, jadi pengulangan tidak berbayar.
Rangkuman hasilnya ada di docs/validasi-data-asli.md.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.common.config import load_settings  # noqa: E402
from edge_sim.common.schemas import Match  # noqa: E402
from edge_sim.data_sources.history import HistoryStore  # noqa: E402
from edge_sim.models import build_model, default_model  # noqa: E402
from edge_sim.news import sentiment  # noqa: E402
from edge_sim.news.llm import make_decider, perplexity_search  # noqa: E402

ZONES = {"NBA": "America/New_York", "EPL": "Europe/London", "CHAMPIONSHIP": "Europe/London", "LALIGA": "Europe/Madrid"}
GAPS = (0.5, 1.0, 1.5)


def local_midnight(match: Match) -> datetime:
    """Awal hari pertandingan di kota setempat: batas akhir semua informasi yang boleh dipakai."""
    zone = ZoneInfo(ZONES[match.league])
    return datetime.combine(match.kickoff.astimezone(zone).date(), datetime.min.time(), zone)


def strict_news(match: Match, news_query: str) -> dict:
    last = local_midnight(match).date() - timedelta(days=1)
    day = f"{last:%m/%d/%Y}"
    found = perplexity_search(sentiment.queries(match, news_query), sentiment.MAX_ARTICLES, {
        "search_after_date_filter": f"{last - timedelta(days=6):%m/%d/%Y}", "search_before_date_filter": day,
        "last_updated_before_filter": day})
    return {"results": [r for r in found.get("results") or []
                        if max(r.get("date") or "9", r.get("last_updated") or "9") <= last.isoformat()]}


def score(match: Match, settings, decide, folder: Path) -> dict:
    path = folder / f"{match.match_id.replace(':', '_').replace('/', '-')}.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    cfg = settings.leagues[match.league]
    articles = sentiment.pick_articles(strict_news(match, cfg.news_query), match, local_midnight(match))
    home = away = 0.0
    if articles:
        home, away = sentiment.parse(decide(*sentiment.request(match, cfg.name, articles)))
    final = {f"{match.home_score}-{match.away_score}", f"{match.away_score}-{match.home_score}"}
    row = {"home": home, "away": away, "articles": len(articles), "links": [a.link for a in articles],
           # Skor akhir basket hampir pasti unik; bila muncul di artikel, saringan tanggalnya bocor.
           "leak": match.league == "NBA" and any(s in a.summary for s in final for a in articles)}
    path.write_text(json.dumps(row), encoding="utf-8")
    return row


def walk_forward(matches: list[Match], settings) -> dict[str, dict[str, float]]:
    """Peluang model sebelum hari pertandingan."""
    probs, models = {}, {}
    done = [m for m in matches if m.finished]
    for match in done:
        cutoff = local_midnight(match)
        if cutoff not in models:
            train = [m for m in done if m.kickoff + settings.backtest.duration(m.sport) <= cutoff]
            models[cutoff] = (build_model(default_model(match.sport, settings.model), match.sport, settings.model)
                              .fit(train, cutoff) if len(train) >= settings.model.min_train_matches else None)
        if models[cutoff]:
            probs[match.match_id] = models[cutoff].predict(match.home_team, match.away_team, match.kickoff).probs
    return probs


def compare(pairs: list[tuple[float, bool]]) -> str:
    """Peluang menurut model dibanding kenyataan, untuk (peluang, terjadi atau tidak)."""
    expected, actual = np.mean([p for p, _ in pairs]), np.mean([happened for _, happened in pairs])
    error = math.sqrt(sum(p * (1 - p) for p, _ in pairs)) / len(pairs)
    return f"menurut model {expected:.1%}, nyatanya {actual:.1%} (beda {actual - expected:+.1%}, galat baku {error:.1%})"


def report(name: str, rows: list[dict]) -> None:
    gap = np.array([r["home"] - r["away"] for r in rows])
    miss = np.array([(r["result"] == "home") - (r["result"] == "away") - r["p_home"] + r["p_away"] for r in rows])
    r = float(np.corrcoef(gap, miss)[0, 1])
    t = r * math.sqrt((len(rows) - 2) / (1 - r * r))
    print(f"\n{name}: {len(rows)} laga, rata-rata {np.mean([x['articles'] for x in rows]):.1f} artikel, "
          f"{sum(not x['articles'] for x in rows)} tanpa berita, {sum(x['leak'] for x in rows)} terduga bocor")
    print(f"  korelasi selisih sentimen dengan kesalahan model: {r:+.3f} (t = {t:+.2f})")
    for limit in GAPS:
        # Satu sisi per laga: tim yang beritanya lebih buruk daripada lawannya sebesar `limit` atau lebih.
        worse = [(x["p_away"], x["result"] == "away") if x["home"] > x["away"] else (x["p_home"], x["result"] == "home")
                 for x in rows if abs(x["home"] - x["away"]) >= limit - 1e-9]
        if worse:
            print(f"  selisih >= {limit}: {len(worse)} tim menang {compare(worse)}")
    # Seri: apakah lebih jarang bila tim unggulan juga mendapat berita yang lebih baik?
    soccer = [x for x in rows if x["p_draw"] is not None]
    backed = [(x["p_draw"], x["result"] == "draw") for x in soccer
              if (x["home"] - x["away"]) * (1 if x["p_home"] >= x["p_away"] else -1) >= 1 - 1e-9]
    if backed:
        print(f"  seri di {len(soccer)} laga: {compare([(x['p_draw'], x['result'] == 'draw') for x in soccer])}")
        print(f"  seri di {len(backed)} laga yang unggulannya mendapat berita lebih baik (>= 1.0): {compare(backed)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    parser.add_argument("--to", dest="end", type=date.fromisoformat, required=True)
    parser.add_argument("--leagues", nargs="+", choices=list(ZONES), default=list(ZONES))
    args = parser.parse_args()
    settings = load_settings()
    decide = make_decider(settings.sentiment.model)
    if decide is None:
        raise SystemExit("PERPLEXITY_API_KEY belum diisi.")
    folder = settings.data_path("datasets", "_analysis", "sentiment")
    folder.mkdir(parents=True, exist_ok=True)
    store, everything = HistoryStore(settings), []
    for league in args.leagues:
        matches = store.load(league).matches
        probs = walk_forward(matches, settings)
        chosen = [m for m in matches
                  if m.match_id in probs and args.start <= local_midnight(m).date() <= args.end]
        with ThreadPoolExecutor(4) as pool:
            scores = list(pool.map(lambda m: score(m, settings, decide, folder), chosen))
        rows = [{**s, "result": m.result, **{f"p_{k}": probs[m.match_id].get(k) for k in ("home", "draw", "away")}}
                for m, s in zip(chosen, scores, strict=True)]
        report(settings.leagues[league].name, rows)
        everything += rows
    if len(args.leagues) > 1:
        report("Semua liga", everything)


if __name__ == "__main__":
    main()
