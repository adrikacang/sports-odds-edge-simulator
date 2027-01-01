"""Analisis tambahan atas dataset nyata. Tidak mengubah perilaku default maupun batas risiko.

Satu backtest walk-forward bawaan per (dataset, model) menghasilkan peluang model; sensitivitas
min_edge dan campuran model+pasar (shrinkage) dihitung dari peluang itu dengan STAKE DATAR
(1 unit per laga, tanpa bankroll/batas harian) agar tidak terpotong saat bankroll virtual habis.

Pakai: python scripts/analyze_historical_odds.py [nama_dataset ...]   (jalankan import_historical_odds.py dahulu)
Keluaran: data/datasets/_analysis/hasil.json dan hasil.md
"""

from __future__ import annotations

import csv
import gzip
import importlib.util
import json
import logging
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.backtest.engine import run_backtest  # noqa: E402
from edge_sim.common.config import load_settings  # noqa: E402
from edge_sim.data_sources.csv_dataset import load_dataset  # noqa: E402
from edge_sim.evaluation.metrics import calibration  # noqa: E402

OUT = ROOT / "data" / "datasets" / "_analysis"
EDGES = [0.04, 0.06, 0.08, 0.10, 0.15]
WEIGHTS = [1.0, 0.75, 0.5, 0.25, 0.1, 0.0]  # bobot model; sisanya peluang pasar tanpa margin

# "tune" dipakai memilih parameter, "test" hanya dievaluasi. Angka = tahun awal musim.
DATASETS = {
    "epl_2005_2015_closing": {"models": ["poisson", "elo", "logistic"], "tune": range(2005, 2010),
                              "test": range(2011, 2015), "min_bets": 100},
    "nba_2011_2022_closing": {"models": ["elo", "logistic"], "tune": range(2011, 2017),
                              "test": range(2017, 2022), "min_bets": 300},
    "championship_2005_2015_closing": {"models": ["poisson", "elo", "logistic"], "tune": range(2005, 2010),
                                       "test": range(2011, 2015), "min_bets": 100},
    "laliga_2005_2015_closing": {"models": ["poisson", "elo", "logistic"], "tune": range(2005, 2010),
                                 "test": range(2011, 2015), "min_bets": 100},
    # Terlalu pendek untuk dibagi: parameter diambil dari periode tune EPL 2005-2010.
    "epl_2015_16_prematch": {"models": ["poisson", "elo", "logistic"], "tune": None,
                             "test": range(2015, 2016), "min_bets": 0},
}


def model_arg(name: str, model: str) -> dict:
    return {"basketball_model" if name.startswith("nba") else "soccer_model": model}


def season_of(moment, sport: str) -> int:
    start_month = 7 if sport == "soccer" else 10
    # Bubble NBA 2020 (Agustus-Oktober) masih musim 2019-20.
    if sport != "soccer" and moment.year == 2020 and moment.month <= 11:
        return 2019
    return moment.year if moment.month >= start_month else moment.year - 1


def collect(name: str, model: str, data, settings) -> list[dict]:
    """Jalankan engine bawaan, lalu satukan peluang, odds, dan hasil tiap laga."""
    result = run_backtest(data.matches, data.quotes, data.signals, settings, **model_arg(name, model))
    matches = {m.match_id: m for m in data.matches}
    rows = []
    for pred, decision in zip(result.predictions, result.decisions):
        match = matches[pred.match_id]
        quotes = {q.kind: q.prices(match.sport) for q in data.quotes[pred.match_id]}
        rows.append({
            "id": pred.match_id, "day": match.kickoff.date().isoformat(),
            "season": season_of(match.kickoff, match.sport.value), "outcome": pred.outcome,
            "model": pred.base, "market": pred.market, "closing": pred.closing,
            "odds": quotes["decision"], "odds_closing": quotes.get("closing"),
            "confidence": decision.confidence,
        })
    return rows


def blend(row: dict, weight: float) -> dict:
    return {k: weight * row["model"][k] + (1 - weight) * row["market"][k] for k in row["model"]}


def flat_bets(rows: list[dict], settings, weight: float = 1.0, min_edge: float = 0.04) -> list[dict]:
    """Aturan pilih sama dengan DecisionEngine (edge terbesar yang lolos), stake 1 unit."""
    bets = []
    for row in rows:
        if row["confidence"] < settings.risk.min_confidence - 1e-12:
            continue
        probs = blend(row, weight)
        edges = {k: probs[k] * row["odds"][k] - 1 for k in probs}
        pick = max(edges, key=edges.get)
        if edges[pick] < min_edge - 1e-12:
            continue
        won = pick == row["outcome"]
        bets.append({
            "day": row["day"], "season": row["season"], "won": won, "odds": row["odds"][pick],
            "pnl": row["odds"][pick] - 1 if won else -1.0, "p": probs[pick], "p_market": row["market"][pick],
            "clv": row["odds"][pick] / row["odds_closing"][pick] - 1,
            "clv_fair": row["odds"][pick] * row["closing"][pick] - 1,
        })
    return bets


def cluster_ci(values, days, samples: int = 4000, seed: int = 0):
    """Interval 95% rata-rata; resampling per HARI karena laga sehari tidak saling bebas."""
    if len(values) < 2:
        return None, None
    keys, index = np.unique(np.asarray(days), return_inverse=True)
    sums = np.bincount(index, weights=np.asarray(values, float))
    counts = np.bincount(index).astype(float)
    rng = np.random.default_rng(seed)
    means = []
    for _ in range(samples):
        draw = rng.integers(0, len(keys), len(keys))
        means.append(sums[draw].sum() / counts[draw].sum())
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)


def bet_summary(bets: list[dict]) -> dict:
    if not bets:
        return {"n": 0}
    mean = lambda key: float(np.mean([b[key] for b in bets]))  # noqa: E731
    low, high = cluster_ci([b["pnl"] for b in bets], [b["day"] for b in bets])
    return {
        "n": len(bets), "roi": mean("pnl"), "lo": low, "hi": high, "hit": mean("won"),
        "p_model": mean("p"), "p_market": mean("p_market"), "odds": mean("odds"),
        "clv": mean("clv"), "clv_fair": mean("clv_fair"),
        "beat_close": float(np.mean([b["clv"] > 1e-12 for b in bets])),
    }


def _brier(p, o):
    return sum((p[k] - (k == o)) ** 2 for k in p)


def scores(rows: list[dict], weight: float = 1.0) -> dict:
    probs = [blend(r, weight) for r in rows]
    model = [_brier(p, r["outcome"]) for p, r in zip(probs, rows)]
    closing = [_brier(r["closing"], r["outcome"]) for r in rows]
    market = [_brier(r["market"], r["outcome"]) for r in rows]
    diff = [a - b for a, b in zip(model, closing)]
    low, high = cluster_ci(diff, [r["day"] for r in rows])
    ll = lambda p, r: -math.log(max(p[r["outcome"]], 1e-12))  # noqa: E731
    return {
        "n": len(rows), "brier": float(np.mean(model)), "brier_market": float(np.mean(market)),
        "brier_closing": float(np.mean(closing)), "diff": float(np.mean(diff)), "diff_lo": low, "diff_hi": high,
        "logloss": float(np.mean([ll(p, r) for p, r in zip(probs, rows)])),
        "logloss_closing": float(np.mean([ll(r["closing"], r) for r in rows])),
    }


def per_season(name: str, model: str, data, settings, rows: list[dict]) -> list[dict]:
    """Per musim: (a) perilaku default dengan bankroll baru tiap musim, (b) stake datar, (c) Brier."""
    out = []
    for season in sorted({r["season"] for r in rows}):
        subset = [r for r in rows if r["season"] == season]
        ids = {r["id"] for r in subset}
        quotes = {k: v for k, v in data.quotes.items() if k in ids}  # riwayat latih tetap lengkap
        result = run_backtest(data.matches, quotes, data.signals, settings, **model_arg(name, model))
        staked = sum(b.decision.stake for b in result.bets)
        flat = bet_summary(flat_bets(subset, settings))
        score = scores(subset)
        out.append({
            "season": f"{season}-{(season + 1) % 100:02d}", "matches": len(subset),
            "bank_bets": len(result.bets),
            "bank_roi": sum(b.pnl for b in result.bets) / staked if staked else None,
            "bank_final": result.final_bankroll, "flat": flat,
            "brier": score["brier"], "brier_closing": score["brier_closing"],
        })
    return out


def max_price_rows(rows: list[dict]) -> tuple[list[dict], int]:
    """Varian optimistis: taruhan pada odds TERTINGGI saat closing (hanya EPL 2005-2015)."""
    spec = importlib.util.spec_from_file_location("imp", ROOT / "scripts" / "import_historical_odds.py")
    imp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imp)
    best = {}
    with gzip.open(imp.RAW / "btb_closing_odds.csv.gz", "rt", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle):
            if row["league"] != imp.FOOTBALL["EPL"]:
                continue
            key = (row["match_date"], imp.make_match_id(
                "EPL", imp.datetime.fromisoformat(row["match_date"]), row["home_team"], row["away_team"]))
            best[key[1]] = {k: float(row[f"max_odds_{c}"]) for k, c in
                            (("home", "home_win"), ("draw", "draw"), ("away", "away_win"))}
    out, rejected = [], 0
    for row in rows:
        prices = best[row["id"]]
        if imp.overround(prices.values()) < -0.05:  # kutipan salah yang mustahil
            rejected += 1
            prices = row["odds"]
        out.append({**row, "odds": prices})
    return out, rejected


def baseline() -> None:
    """Pembanding tanpa model: margin rata-rata dan ROI bila SEMUA pilihan dipertaruhkan 1 unit."""
    for name in DATASETS:
        data = load_dataset(ROOT / "data" / "datasets" / name)
        margins, pnl = [], []
        for match in data.matches:
            for quote in data.quotes.get(match.match_id, []):
                if quote.kind != "decision":
                    continue
                prices = quote.prices(match.sport)
                margins.append(sum(1 / v for v in prices.values()) - 1)
                pnl.append(np.mean([v - 1 if k == match.result else -1 for k, v in prices.items()]))
        print(f"{name}: laga={len(pnl)} margin={np.mean(margins):.2%} roi_semua_pilihan={np.mean(pnl):+.2%}")


def main() -> None:
    logging.disable(logging.CRITICAL)
    if "--baseline" in sys.argv:
        return baseline()
    settings = load_settings()
    OUT.mkdir(parents=True, exist_ok=True)
    chosen = [a for a in sys.argv[1:] if not a.startswith("-")]
    if unknown := set(chosen) - set(DATASETS):
        raise SystemExit(f"dataset tidak dikenal: {', '.join(sorted(unknown))}")
    stored = OUT / "hasil.json"  # dataset yang tidak dipilih mempertahankan hasil lamanya
    report = json.loads(stored.read_text(encoding="utf-8")) if chosen and stored.is_file() else {}
    tuned_epl = {m: item.get("best_roi") for m, item in report.get("epl_2005_2015_closing", {}).items()}
    for name, cfg in DATASETS.items():
        if chosen and name not in chosen:
            continue
        data = load_dataset(ROOT / "data" / "datasets" / name)
        entry = report[name] = {}
        all_rows = {}
        for model in cfg["models"]:
            print(name, model, flush=True)
            rows = all_rows[model] = collect(name, model, data, settings)
            test = [r for r in rows if r["season"] in cfg["test"]]
            item = entry[model] = {
                "all_scores": scores(rows), "all_flat": bet_summary(flat_bets(rows, settings)),
                "test_scores": scores(test), "test_flat": bet_summary(flat_bets(test, settings)),
                "seasons": per_season(name, model, data, settings, rows),
                "calibration_model": calibration([r["model"] for r in rows], [r["outcome"] for r in rows]),
                "calibration_closing": calibration([r["closing"] for r in rows], [r["outcome"] for r in rows]),
            }
            if cfg["tune"] is not None:
                tune = [r for r in rows if r["season"] in cfg["tune"]]
                grid = [{"w": w, "edge": e, "tune": bet_summary(flat_bets(tune, settings, w, e)),
                         "test": bet_summary(flat_bets(test, settings, w, e))} for w in WEIGHTS for e in EDGES]
                weights = [{"w": w, "tune": scores(tune, w), "test": scores(test, w)} for w in WEIGHTS]
                best_w = min(weights, key=lambda x: x["tune"]["logloss"])["w"]
                usable = [g for g in grid if g["tune"]["n"] >= cfg["min_bets"]]
                best = max(usable, key=lambda g: g["tune"]["roi"]) if usable else None
                item.update(grid=grid, weights=weights, best_w_logloss=best_w, best_roi=best,
                            tune_flat=bet_summary(flat_bets(tune, settings)))
                if name.startswith("epl"):
                    tuned_epl[model] = best
            else:
                tuned = tuned_epl.get(model)
                if tuned:
                    item["tuned_from_2005_2010"] = {
                        "w": tuned["w"], "edge": tuned["edge"],
                        "result": bet_summary(flat_bets(rows, settings, tuned["w"], tuned["edge"]))}
                item["grid"] = [{"w": w, "edge": e, "test": bet_summary(flat_bets(rows, settings, w, e))}
                                for w in WEIGHTS for e in EDGES]
                every = [(r["odds"][k] / r["odds_closing"][k] - 1, r["odds"][k] * r["closing"][k] - 1)
                         for r in rows for k in r["odds"]]
                item["all_selections_baseline"] = {"n": len(every),
                                                   "clv": float(np.mean([a for a, _ in every])),
                                                   "clv_fair": float(np.mean([b for _, b in every]))}
            if name == "epl_2005_2015_closing":
                best_rows, rejected = max_price_rows(rows)
                item["max_price"] = {
                    "rejected_quotes": rejected,
                    "all": bet_summary(flat_bets(best_rows, settings)),
                    "test": bet_summary(flat_bets([r for r in best_rows if r["season"] in cfg["test"]], settings)),
                }
        (OUT / "hasil.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    (OUT / "hasil.md").write_text(render(report), encoding="utf-8")
    print("ditulis:", OUT)


def _pc(value, digits=1):
    return "-" if value is None else f"{value * 100:+.{digits}f}%"


def _bets(s):
    if not s.get("n"):
        return "0 | - | - | - | -"
    return (f"{s['n']} | {_pc(s['roi'])} | {_pc(s['lo'])} s.d. {_pc(s['hi'])} | "
            f"{_pc(s['clv'], 2)} | {_pc(s['clv_fair'], 2)}")


def render(report: dict) -> str:
    lines = ["# Keluaran mentah analyze_historical_odds.py", ""]
    for name, models in report.items():
        lines += [f"## {name}", "", "### Akurasi peluang (Brier)", "",
                  "| Model | Periode | Laga | Model | Closing | Selisih (95%) | LogLoss model / closing |",
                  "|---|---|---|---|---|---|---|"]
        for model, item in models.items():
            for label, key in (("semua", "all_scores"), ("uji", "test_scores")):
                s = item[key]
                lines.append(f"| {model} | {label} | {s['n']} | {s['brier']:.4f} | {s['brier_closing']:.4f} | "
                             f"{s['diff']:+.4f} ({s['diff_lo']:+.4f} s.d. {s['diff_hi']:+.4f}) | "
                             f"{s['logloss']:.4f} / {s['logloss_closing']:.4f} |")
        lines += ["", "### Stake datar, default (w=1, min_edge 4%)", "",
                  "| Model | Periode | Taruhan | ROI | 95% | CLV | CLV fair | hit | p model | p pasar |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for model, item in models.items():
            for label, key in (("semua", "all_flat"), ("tune", "tune_flat"), ("uji", "test_flat")):
                if key in item:
                    s = item[key]
                    extra = f"{s['hit']:.3f} | {s['p_model']:.3f} | {s['p_market']:.3f}" if s["n"] else "- | - | -"
                    lines.append(f"| {model} | {label} | {_bets(s)} | {extra} |")
        lines += ["", "### Per musim", "",
                  "| Model | Musim | Laga | Taruhan (bankroll) | ROI bankroll | Akhir (juta) | "
                  "Taruhan datar | ROI datar | 95% | CLV | CLV fair | Brier model | Brier closing |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for model, item in models.items():
            for s in item["seasons"]:
                lines.append(f"| {model} | {s['season']} | {s['matches']} | {s['bank_bets']} | {_pc(s['bank_roi'])} | "
                             f"{s['bank_final'] / 1e6:.2f} | {_bets(s['flat'])} | {s['brier']:.4f} | "
                             f"{s['brier_closing']:.4f} |")
        for model, item in models.items():
            if "weights" in item:
                lines += ["", f"### {model}: campuran model+pasar (w = bobot model)", "",
                          "| w | Brier tune | LogLoss tune | Brier uji | LogLoss uji | Selisih Brier uji (95%) |",
                          "|---|---|---|---|---|---|"]
                for x in item["weights"]:
                    t = x["test"]
                    lines.append(f"| {x['w']} | {x['tune']['brier']:.4f} | {x['tune']['logloss']:.4f} | "
                                 f"{t['brier']:.4f} | {t['logloss']:.4f} | {t['diff']:+.4f} "
                                 f"({t['diff_lo']:+.4f} s.d. {t['diff_hi']:+.4f}) |")
                lines.append(f"\nw terbaik (log loss tune): {item['best_w_logloss']}")
            if "grid" in item:
                lines += ["", f"### {model}: grid min_edge x w", "",
                          "| w | min_edge | tune n | tune ROI | uji n | uji ROI | uji 95% | uji CLV fair |",
                          "|---|---|---|---|---|---|---|---|"]
                for g in item["grid"]:
                    a, b = g.get("tune", {"n": 0}), g["test"]
                    if not a.get("n") and not b.get("n"):
                        continue
                    lines.append(f"| {g['w']} | {g['edge']} | {a.get('n', 0)} | {_pc(a.get('roi'))} | {b['n']} | "
                                 f"{_pc(b.get('roi'))} | {_pc(b.get('lo'))} s.d. {_pc(b.get('hi'))} | "
                                 f"{_pc(b.get('clv_fair'))} |")
            for key in ("best_roi", "tuned_from_2005_2010", "max_price", "all_selections_baseline"):
                if item.get(key):
                    lines += ["", f"**{model} {key}:** `{json.dumps(item[key])}`"]
            lines += ["", f"### {model}: kalibrasi (p prediksi / frekuensi / n)", "",
                      "| model | closing |", "|---|---|"]
            left, right = item["calibration_model"], item["calibration_closing"]
            for i in range(max(len(left), len(right))):
                cell = lambda t: f"{t[i]['p_mean']:.3f} / {t[i]['observed']:.3f} / {t[i]['n']}" if i < len(t) else ""  # noqa: E731,B023
                lines.append(f"| {cell(left)} | {cell(right)} |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
