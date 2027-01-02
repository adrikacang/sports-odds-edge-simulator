"""Laporan backtest: report.md, summary.json, bets.csv, bankroll.png, calibration.png."""

from __future__ import annotations

import csv
import json
from pathlib import Path

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: E402
except (ImportError, OSError):  # mis. diblokir Smart App Control
    plt = None

from ..backtest.engine import BacktestResult
from .metrics import bet_rows, by_league, calibration_series, summarize


def _fmt_money(value: float) -> str:
    return f"Rp{value:,.0f}".replace(",", ".")


def _fmt_pct(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{value * 100:.{digits}f}%"


def _fmt_num(value: float | None, digits: int = 4) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def plot_bankroll(result: BacktestResult, path: Path) -> None:
    fig, axis = plt.subplots(figsize=(9, 4.5), dpi=120)
    times = [t for t, _ in result.equity]
    unit, label = (1_000_000, "juta") if result.initial_bankroll >= 1_000_000 else (1_000, "ribu")
    values = [v / unit for _, v in result.equity]
    axis.plot(times, values, color="#20808D", linewidth=1.6, drawstyle="steps-post")
    axis.axhline(result.initial_bankroll / unit, color="#77766F", linestyle="--", linewidth=1)
    axis.set_title("Bankroll virtual")
    axis.set_ylabel(f"{label} rupiah")
    axis.grid(alpha=0.25)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_calibration(result: BacktestResult, path: Path) -> None:
    series = calibration_series(result)
    fig, axis = plt.subplots(figsize=(6, 6), dpi=120)
    axis.plot([0, 1], [0, 1], color="#77766F", linestyle="--", linewidth=1, label="sempurna")
    for key, label, color, marker in (("model", "model", "#20808D", "o"), ("closing", "closing line", "#B27632", "s")):
        rows = series[key]
        if rows:
            axis.plot([r["p_mean"] for r in rows], [r["observed"] for r in rows],
                      color=color, marker=marker, label=label)
    axis.set_title("Kurva kalibrasi")
    axis.set_xlabel("peluang prediksi")
    axis.set_ylabel("frekuensi terjadi")
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.grid(alpha=0.25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def markdown_report(result: BacktestResult, summary: dict, synthetic: bool) -> str:
    lines = ["# Laporan backtest (simulasi, modal virtual)", ""]
    if synthetic:
        lines += ["> Data SINTETIS: hasil ini bukan bukti edge di pasar nyata.", ""]
    v = summary["verdict"]
    lines += [f"**Vonis: {v['title']}.** {v['detail']}", "", "## Parameter", ""]
    lines += [f"- {key}: {value}" for key, value in result.params.items()]
    lines += ["", "## Ringkasan", "", "| Metrik | Nilai |", "|---|---|"]
    rows = [
        ("Laga dinilai", summary["n_matches"]),
        ("Taruhan virtual", summary["n_bets"]),
        ("Hit rate", _fmt_pct(summary["hit_rate"])),
        ("Modal awal", _fmt_money(summary["initial_bankroll"])),
        ("Bankroll akhir", _fmt_money(summary["final_bankroll"])),
        ("Laba/rugi", _fmt_money(summary["profit"])),
        ("ROI (dari total stake)", _fmt_pct(summary["roi"], 2)),
        ("Interval 95% ROI", f"{_fmt_pct(summary['roi_ci_low'])} s.d. {_fmt_pct(summary['roi_ci_high'])}"),
        ("CLV rata-rata (vs odds closing)", _fmt_pct(summary["clv_mean"], 2)),
        ("CLV rata-rata (vs peluang closing tanpa margin)", _fmt_pct(summary["clv_fair_mean"], 2)),
        ("Porsi taruhan mengalahkan closing", _fmt_pct(summary["clv_beat_rate"])),
        ("Max drawdown", _fmt_pct(summary["max_drawdown"])),
        ("Brier model", _fmt_num(summary["brier_model"])),
        ("Brier model tanpa berita", _fmt_num(summary["brier_model_no_news"])),
        ("Brier pasar (saat keputusan)", _fmt_num(summary["brier_market"])),
        ("Brier closing line", _fmt_num(summary["brier_closing"])),
    ]
    lines += [f"| {name} | {value} |" for name, value in rows]
    lines += ["", "## Per liga", "", "| Liga | Taruhan | Laba/rugi | ROI | CLV |", "|---|---|---|---|---|"]
    for row in by_league(result):
        lines.append(
            f"| {row['league']} | {row['n_bets']} | {_fmt_money(row['profit'])} | "
            f"{_fmt_pct(row['roi'], 2)} | {_fmt_pct(row['clv_mean'], 2)} |"
        )
    lines += ["", "## Grafik", "", "![Bankroll](bankroll.png)", "", "![Kalibrasi](calibration.png)", ""]
    return "\n".join(lines)


def write_report(result: BacktestResult, out_dir: Path, synthetic: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(result)
    if plt is not None:
        plot_bankroll(result, out_dir / "bankroll.png")
        plot_calibration(result, out_dir / "calibration.png")
    (out_dir / "report.md").write_text(markdown_report(result, summary, synthetic), encoding="utf-8")
    (out_dir / "summary.json").write_text(
        json.dumps({"params": result.params, "summary": summary}, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    rows = bet_rows(result)
    with (out_dir / "bets.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["kickoff"])
        writer.writeheader()
        writer.writerows(rows)
    return summary
