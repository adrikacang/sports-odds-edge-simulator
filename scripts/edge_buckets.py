"""Apakah edge yang lebih besar memang lebih menguntungkan? Dasar pemilihan risk.max_edge.

    python scripts/edge_buckets.py

Tiap pilihan yang lolos aturan edge minimum dan confidence dipasangi 1 unit pada closing odds nyata, jadi hasilnya
tidak bergantung pada modal. Batas edge dipilih dari laga sebelum SPLIT dan diuji pada laga sesudahnya.
Hanya menghitung: tidak menulis ke ledger maupun folder laporan.
Rangkuman hasilnya ada di docs/validasi-data-asli.md.
"""

from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.backtest import engine  # noqa: E402
from edge_sim.backtest.service import dataset_folders, get_dataset  # noqa: E402
from edge_sim.common.config import load_settings  # noqa: E402

EDGES = [0.04, 0.10, 0.20, 0.30, 0.50, float("inf")]
ODDS = [1.0, 2.0, 3.0, 5.0, 8.0, float("inf")]
CAPS = [None, 0.50, 0.40, 0.30, 0.20, 0.15, 0.10]
SPLIT = date(2010, 7, 1)


def picks(key: str) -> list[dict]:
    settings = load_settings()
    settings.risk.max_edge = None  # semua pilihan diperlukan agar batasnya bisa dibandingkan
    data = get_dataset(settings, key)
    result = engine.run_backtest(data.matches, data.quotes, data.signals, settings)
    risk = settings.risk
    return [
        {"key": key, "day": decision.kickoff.date(), "edge": decision.edge, "odds": decision.odds,
         "p_model": decision.p_model, "p_market": decision.p_market, "won": decision.selection == prediction.outcome}
        for decision, prediction in zip(result.decisions, result.predictions, strict=True)
        if decision.selection and decision.edge >= risk.min_edge and decision.confidence >= risk.min_confidence
    ]


def roi(rows: list[dict]) -> float:
    return mean(r["odds"] * r["won"] - 1 for r in rows)


def interval(rows: list[dict], draws: int = 1000) -> tuple[float, float]:
    """Rentang 95% dengan bootstrap per hari laga (laga pada hari yang sama tidak bebas satu sama lain)."""
    days: dict = {}
    for r in rows:
        days.setdefault((r["key"], r["day"]), []).append(r["odds"] * r["won"] - 1)
    sums = [(sum(v), len(v)) for v in days.values()]
    rng = random.Random(1)
    found = []
    for _ in range(draws):
        sample = rng.choices(sums, k=len(sums))
        found.append(sum(s for s, _ in sample) / sum(n for _, n in sample))
    found.sort()
    return found[int(0.025 * draws)], found[int(0.975 * draws) - 1]


def table(title: str, rows: list[dict], field: str, edges: list[float], percent: bool) -> None:
    print(f"\n### {title}\n\n| {field} | Pilihan | Peluang model | Peluang pasar | Kenyataan | ROI | Rentang 95% |")
    print("|---|---|---|---|---|---|---|")
    for low, high in zip(edges, edges[1:]):
        group = [r for r in rows if low <= r[field] < high]
        if len(group) < 30:
            continue
        name = (lambda v: f"{v:.0%}") if percent else (lambda v: f"{v:g}")
        label = f"{name(low)} ke atas" if high == float("inf") else f"{name(low)} - {name(high)}"
        down, up = interval(group)
        print(f"| {label} | {len(group)} | {mean(r['p_model'] for r in group):.1%} | "
              f"{mean(r['p_market'] for r in group):.1%} | {mean(r['won'] for r in group):.1%} | {roi(group):+.1%} | "
              f"{down:+.1%} s.d. {up:+.1%} |")


def caps_table(rows: list[dict]) -> None:
    tuning, test = ([r for r in rows if (r["day"] < SPLIT) is first] for first in (True, False))
    print(f"\n### Sepak bola, batas edge (dipilih dari laga sebelum {SPLIT}, diuji sesudahnya)\n")
    print("| Batas edge | Pilihan (memilih) | ROI | Pilihan (menguji) | ROI | Rentang 95% |\n|---|---|---|---|---|---|")
    for cap in CAPS:
        before, after = ([r for r in part if cap is None or r["edge"] <= cap] for part in (tuning, test))
        down, up = interval(after)
        print(f"| {'tanpa batas' if cap is None else f'{cap:.0%}'} | {len(before)} | {roi(before):+.1%} | {len(after)} | "
              f"{roi(after):+.1%} | {down:+.1%} s.d. {up:+.1%} |")


def main() -> None:
    keys = [key for key in dataset_folders(load_settings()) if key.endswith("_closing")]
    with ProcessPoolExecutor(min(4, len(keys))) as pool:
        found = dict(zip(keys, pool.map(picks, keys)))
    soccer = [r for key, rows in found.items() if not key.startswith("nba") for r in rows]
    table("Sepak bola (EPL, Championship, La Liga), menurut edge", soccer, "edge", EDGES, True)
    table("Sepak bola, menurut odds", soccer, "odds", ODDS, False)
    caps_table(soccer)
    for key, rows in found.items():
        table(f"{key}, menurut edge", rows, "edge", EDGES, True)


if __name__ == "__main__":
    main()
