"""Menjalankan backtest dari folder dataset CSV (dipakai halaman web dan CLI)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..common.config import Settings
from ..data_sources.csv_dataset import Dataset, load_dataset
from ..evaluation.metrics import bet_rows, by_league, calibration_series
from ..evaluation.report import write_report
from .engine import run_backtest

_cache: dict[Path, tuple[tuple, Dataset]] = {}


def dataset_folders(settings: Settings) -> dict[str, Path]:
    """`sample` (sintetis) plus setiap folder data/datasets/<nama> yang punya matches.csv."""
    folders = {"sample": settings.data_path("sample")}
    extra = settings.data_path("datasets")
    if extra.is_dir():
        folders.update({p.name: p for p in sorted(extra.iterdir()) if p.is_dir() and p.name != "sample"})
    return {key: path for key, path in folders.items() if (path / "matches.csv").is_file()}


def get_dataset(settings: Settings, key: str) -> Dataset:
    folder = dataset_folders(settings).get(key)
    if folder is None:
        raise KeyError(f"dataset tidak ditemukan: {key}")
    stamp = tuple(
        (folder / name).stat().st_mtime if (folder / name).is_file() else 0
        for name in ("matches.csv", "odds.csv", "news.csv")
    )
    cached = _cache.get(folder)
    if not cached or cached[0] != stamp:
        _cache[folder] = (stamp, load_dataset(folder))
    return _cache[folder][1]


def describe_datasets(settings: Settings) -> list[dict]:
    items = []
    for key in dataset_folders(settings):
        try:
            data = get_dataset(settings, key)
        except (ValueError, OSError) as exc:
            items.append({"key": key, "label": f"{key} (rusak: {exc})", "synthetic": False,
                          "from": None, "to": None, "leagues": []})
            continue
        times = [m.kickoff for m in data.matches]
        items.append({
            "key": key,
            "label": "Data sintetis (contoh)" if key == "sample" else key,
            "synthetic": key == "sample",
            "from": min(times).strftime("%Y-%m-%dT%H:%M:%SZ") if times else None,
            "to": max(times).strftime("%Y-%m-%dT%H:%M:%SZ") if times else None,
            "leagues": list(data.leagues().values()),
        })
    return items


def run_dataset_backtest(
    settings: Settings,
    dataset: str = "sample",
    leagues: list[str] | None = None,
    soccer_model: str | None = None,
    basketball_model: str | None = None,
    initial_bankroll: float | None = None,
    use_news: bool = True,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    data = get_dataset(settings, dataset)
    result = run_backtest(
        data.matches, data.quotes, data.signals, settings, initial_bankroll=initial_bankroll,
        soccer_model=soccer_model, basketball_model=basketball_model, use_news=use_news,
        leagues=leagues or None, start=start_date, end=end_date,
    )
    if not result.predictions:
        raise ValueError("Tidak ada laga yang bisa dinilai pada filter ini (cek liga, tanggal, dan riwayat).")
    base = f"bt-{datetime.now(ZoneInfo(settings.app.timezone)):%Y%m%d-%H%M%S}"
    run_id, counter = base, 2
    while settings.data_path("runs", run_id).exists():
        run_id, counter = f"{base}-{counter}", counter + 1
    folder = settings.data_path("runs", run_id)
    synthetic = dataset == "sample"
    summary = write_report(result, folder, synthetic)
    return {
        "run_id": run_id,
        "dataset": dataset,
        "synthetic": synthetic,
        "report_dir": str(folder),
        "params": result.params,
        "summary": summary,
        "equity": [{"t": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "bankroll": round(v, 2)} for t, v in result.equity],
        "calibration": calibration_series(result),
        "by_league": by_league(result),
        "bets": bet_rows(result),
    }
