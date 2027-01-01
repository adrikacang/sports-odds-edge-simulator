"""Bandingkan batas per taruhan dan per hari pada odds nyata, dengan modal baru setiap musim.

    python scripts/compare_limits.py
    python scripts/compare_limits.py --limits 0.10/0.20 0.10/0.20/0.20

Hanya menghitung: tidak menulis ke ledger maupun folder laporan, dan tidak mengubah config.yaml.
Rangkuman hasilnya ada di docs/validasi-data-asli.md.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.backtest import engine  # noqa: E402
from edge_sim.backtest.service import dataset_folders, get_dataset  # noqa: E402
from edge_sim.common.config import load_settings  # noqa: E402

# Per taruhan / per hari [/ edge maksimum]: batas awal, batas antara, tanpa batas edge, dan yang dipakai sekarang.
LIMITS = ["0.02/0.06", "0.10/0.06", "0.10/0.20", "0.10/0.20/0.20"]
MIN_MATCHES = 100  # musim yang terpotong diabaikan


def flat_roi(result, risk) -> tuple[int, float]:
    """ROI bila setiap pilihan yang lolos edge dan confidence dipasangi 1 unit (tidak bergantung pada modal)."""
    returns = [
        decision.odds * (decision.selection == prediction.outcome) - 1
        for decision, prediction in zip(result.decisions, result.predictions, strict=True)
        if decision.selection and risk.edge_ok(decision.edge) and decision.confidence >= risk.min_confidence
    ]
    return len(returns), mean(returns)


def compare(limits: list[str], key: str) -> dict:
    settings = load_settings()
    data = get_dataset(settings, key)
    build, fitted = engine.build_model, {}

    class Cached:
        """Model tidak bergantung pada batas risiko, jadi cukup dilatih sekali untuk semua skenario."""

        def __init__(self, *args):
            self.args = args

        def fit(self, train, moment):
            slot = (self.args[0], moment, len(train))
            if slot not in fitted:
                fitted[slot] = build(*self.args).fit(train, moment)
            return fitted[slot]

    engine.build_model = Cached
    years = sorted({m.kickoff.year for m in data.matches})
    full = engine.run_backtest(data.matches, data.quotes, data.signals, settings)
    table = {"key": key, "flat": flat_roi(full, settings.risk), "limits": {}}
    for limit in limits:
        per_bet, per_day, *cap = map(float, limit.split("/"))
        risk = settings.risk.model_copy(update={"max_stake_pct": per_bet, "max_daily_exposure_pct": per_day,
                                                "max_edge": cap[0] if cap else None})
        changed = settings.model_copy(update={"risk": risk})
        seasons = {}
        for year in [years[0] - 1, *years]:
            run = engine.run_backtest(data.matches, data.quotes, data.signals, changed,
                                      start=date(year, 8, 1), end=date(year + 1, 7, 31))
            if len(run.predictions) >= MIN_MATCHES:
                seasons[f"{year}-{(year + 1) % 100:02d}"] = run.final_bankroll
        table["limits"][limit] = seasons
    return table


def row(name: str, limit: str, final: list[float], start: float) -> str:
    wins = sum(value > start for value in final)
    return f"| {name} | {limit} | {len(final)} | {wins} | {mean(final):,.0f} | {min(final):,.0f} | {max(final):,.0f} |"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="+")
    parser.add_argument("--limits", nargs="+", default=LIMITS,
                        help="per taruhan/per hari[/edge maksimum], mis. 0.10/0.20/0.20")
    args = parser.parse_args()
    settings = load_settings()
    keys = args.datasets or [key for key in dataset_folders(settings) if key.endswith("_closing")]
    start = settings.app.initial_bankroll
    print(f"Modal awal tiap musim {start:,.0f}, minimum {settings.risk.min_stake:,.0f}\n")
    print("| Dataset | Batas | Musim | Untung | Rata-rata modal akhir | Terburuk | Terbaik |\n|---|---|---|---|---|---|---|")
    notes, total = [], {limit: [] for limit in args.limits}
    with ProcessPoolExecutor(min(4, len(keys))) as pool:
        for table in pool.map(partial(compare, args.limits), keys):
            for limit, seasons in table["limits"].items():
                total[limit] += seasons.values()
                print(row(table["key"], limit, list(seasons.values()), start))
            count, roi = table["flat"]
            notes.append(f"{table['key']}: {roi:+.1%} dari {count} pilihan")
    for limit, final in total.items():
        print(row("semua", limit, final, start))
    print("\nROI taruhan datar (1 unit, seluruh periode):", *notes, sep="\n- ")


if __name__ == "__main__":
    main()
