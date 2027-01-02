"""CLI: python -m edge_sim <perintah>. Mode simulasi saja; tidak ada fungsi memasang taruhan ke bandar."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import webbrowser
from datetime import date, timedelta

from .common.config import load_settings
from .common.logging import setup_logging


def _print(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def _open_file(path) -> None:
    """Buka berkas dengan aplikasi bawaan (Excel, LibreOffice)."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)], check=False)
    except OSError as exc:
        print(f"Berkas tidak bisa dibuka otomatis ({exc}). Buka manual: {path}")


def _print_champion(result: dict, limit: int = 15) -> None:
    """Tabel peluang juara untuk terminal."""
    if not result["teams"]:
        print(result["note"])
        return
    print(f"{result['name']} {result['season']} (simulasi, bukan saran taruhan)")
    print(f"{result['stage_label']}. {result['simulations']} skenario.")
    if result["champion"]:
        print(f"Juara: {result['champion']}")
    print(f"{'Klub':<26}{'Peringkat':>10}{'Juara':>9}{'Odds wajar':>12}{'Final':>9}{'Semifinal':>11}")
    for row in result["teams"][:limit]:
        odds = "-" if row["fair_odds"] is None else f"{row['fair_odds']:.2f}"
        print(f"{row['team']:<26}{row['rank']:>10}{row['p_title']:>9.1%}{odds:>12}{row['p_final']:>9.1%}{row['p_sf']:>11.1%}")


def _refresh_stale(service, max_age: timedelta = timedelta(hours=12)) -> None:
    """Muat ulang riwayat yang kosong atau sudah lama, agar Excel tidak kosong di PC baru."""
    settings = service.settings
    for league, cfg in settings.leagues.items():
        if (cfg.balldontlie and not settings.secret("BALLDONTLIE_API_KEY")
                and not settings.data_path("history", f"{league}.csv").is_file()):
            continue  # belum ada sumber data NBA yang bisa dimuat
        updated = service.history.load(league).updated_at
        if updated and service.now() - updated < max_age:
            continue
        first = "sekitar 20 menit" if cfg.strength_leagues else "beberapa menit"
        print(f"Memperbarui data {league} (pemakaian pertama bisa {first})...", file=sys.stderr)
        try:
            service.refresh_history(league)
        except Exception as exc:  # satu sumber gagal tidak menghentikan liga lain
            print(f"{league}: {exc}", file=sys.stderr)


def _daily(service, days: float) -> dict:
    """Alur harian yang sama dengan workflow n8n, untuk Task Scheduler/cron tanpa Docker."""
    errors: list[str] = []
    for league in service.settings.leagues:
        try:
            service.refresh_history(league)
        except Exception as exc:  # satu sumber gagal tidak menghentikan liga lain
            errors.append(f"{league}: {exc}")
    scores = service.check_scores()
    targets = service.news_targets(days=days)["matches"]
    news = service.refresh_news([m["match_id"] for m in targets]) if targets else None
    found = service.candidates(days=days)
    from .common.schemas import Candidate

    gate = service.check_sentiment([Candidate(**c) for c in found["candidates"]])
    decisions = service.decide(gate["candidates"], record=True)
    account = service.account()
    return {
        "settled": scores["settled"],
        "news": news and {k: news[k] for k in ("signals", "llm_calls", "tokens_estimated", "searches")},
        "decisions": [
            {k: getattr(d, k) for k in ("match_id", "market", "selection", "odds", "p_model", "edge", "stake",
                                        "action", "alasan")}
            for d in decisions
        ],
        "skipped_matches": found["skipped"],
        "bankroll": account["bankroll"],
        "errors": errors + scores["errors"] + found["errors"] + gate["errors"],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="edge-sim", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    web = sub.add_parser("web", help="jalankan halaman web lokal")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.add_argument("--open", action="store_true", help="buka halaman di browser")
    sample = sub.add_parser("sample-data", help="buat ulang dataset CSV sintetis")
    sample.add_argument("--seed", type=int, default=2027)
    backtest = sub.add_parser("backtest", help="backtest walk-forward + laporan")
    backtest.add_argument("--dataset", default="sample")
    backtest.add_argument("--leagues", nargs="*")
    backtest.add_argument("--soccer-model", choices=["poisson", "elo", "logistic"])
    backtest.add_argument("--basketball-model", choices=["elo", "logistic"])
    backtest.add_argument("--bankroll", type=float)
    backtest.add_argument("--no-news", action="store_true")
    backtest.add_argument("--start", type=date.fromisoformat)
    backtest.add_argument("--end", type=date.fromisoformat)
    refresh = sub.add_parser("refresh", help="muat riwayat hasil dan jadwal")
    refresh.add_argument("--league")
    daily = sub.add_parser("daily", help="alur harian: data, skor, berita, keputusan virtual")
    daily.add_argument("--days", type=float, default=1)
    closing = sub.add_parser("closing", help="simpan closing odds untuk taruhan yang segera mulai")
    closing.add_argument("--window", type=float, default=None, help="menit sebelum kickoff")
    sub.add_parser("check-scores", help="selesaikan taruhan virtual yang sudah ada skornya")
    picks = sub.add_parser("picks", help="buat Excel daftar taruhan virtual (tim dan jumlah)")
    picks.add_argument("--days", type=float, default=2)
    picks.add_argument("--out", help="lokasi file .xlsx (default data/picks/)")
    picks.add_argument("--odds-file", help="Excel berisi lembar 'Isi Odds' yang sudah diisi")
    picks.add_argument("--no-record", action="store_true", help="jangan catat di ledger")
    picks.add_argument("--open", action="store_true", help="buka Excel setelah dibuat")
    champion = sub.add_parser("champion", help="peluang juara Liga Champions dan odds wajarnya")
    champion.add_argument("--league", default="UCL")
    champion.add_argument("--simulations", type=int, default=20_000)
    champion.add_argument("--all", action="store_true", help="tampilkan semua 36 klub")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    settings = load_settings()
    setup_logging(settings.app.log_level, settings.root / "logs", console=args.command == "web")

    if args.command == "web":
        import uvicorn

        from .live.service import LiveService
        from .web.app import create_app

        print(f"Buka http://{args.host}:{args.port} (Ctrl+C untuk berhenti)")
        if args.open:
            threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{args.port}"]).start()
        uvicorn.run(create_app(LiveService(settings)), host=args.host, port=args.port, log_level="warning")
    elif args.command == "sample-data":
        from .data_sources.csv_dataset import write_dataset
        from .data_sources.synthetic import generate

        dataset = generate(args.seed)
        write_dataset(settings.data_path("sample"), dataset)
        print(f"{len(dataset.matches)} laga sintetis ditulis ke {settings.data_path('sample')}")
    elif args.command == "backtest":
        from .backtest.service import run_dataset_backtest

        run = run_dataset_backtest(
            settings, args.dataset, args.leagues, args.soccer_model, args.basketball_model, args.bankroll,
            not args.no_news, args.start, args.end,
        )
        with open(f"{run['report_dir']}/report.md", encoding="utf-8") as handle:
            print(handle.read())
        print(f"Laporan dan grafik: {run['report_dir']}")
    else:
        from .live.service import LiveService

        service = LiveService(settings)
        if args.command == "refresh":
            for league in [args.league] if args.league else list(settings.leagues):
                try:
                    _print(service.refresh_history(league))
                except Exception as exc:
                    _print({"league": league, "error": str(exc)})
        elif args.command == "daily":
            _print(_daily(service, args.days))
            path = service.picks_path()
            service.export_picks(path, days=max(args.days, 2), record=False)
            print(f"Excel: {path}")
        elif args.command == "picks":
            _refresh_stale(service)
            if args.odds_file:
                _print(service.import_odds(args.odds_file))
            path = args.out or service.picks_path()
            _print(service.export_picks(path, days=args.days, record=not args.no_record))
            print(f"Excel: {path}")
            if args.open:
                _open_file(path)
        elif args.command == "champion":
            _print_champion(service.champion(args.league, args.simulations), 36 if args.all else 15)
        elif args.command == "closing":
            _print(service.closing_snapshot(args.window))
        elif args.command == "check-scores":
            result = service.check_scores()
            result.pop("account")
            _print(result)


if __name__ == "__main__":
    main()
