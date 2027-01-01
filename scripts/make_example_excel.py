"""Buat contoh Excel dari data SINTETIS: python scripts/make_example_excel.py [--out contoh/...xlsx]

Menjalankan alur paper trading yang sama seperti data asli, pada "hari ini" buatan di dalam dataset sintetis.
"""

import argparse
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edge_sim.common.config import LeagueCfg, load_settings  # noqa: E402
from edge_sim.common.schemas import Sport  # noqa: E402
from edge_sim.data_sources.history import LeagueData  # noqa: E402
from edge_sim.data_sources.synthetic import generate  # noqa: E402
from edge_sim.export.excel import write_picks_workbook  # noqa: E402
from edge_sim.ledger.db import Ledger  # noqa: E402
from edge_sim.live.service import LiveService  # noqa: E402

NOTE = "CONTOH FORMAT dari data SINTETIS (tim dan odds fiktif). Bukan pertandingan sungguhan."


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=root / "contoh" / "contoh-daftar-taruhan-virtual.xlsx")
    args = parser.parse_args()

    dataset = generate(2027)
    # "Sekarang": pagi hari pada akhir pekan di pertengahan musim kedua.
    anchor = next(m for m in dataset.matches if m.league == "EPL-SIM" and m.kickoff.month == 1
                  and m.kickoff.year == 2026)
    now = anchor.kickoff - timedelta(hours=8)
    with tempfile.TemporaryDirectory() as folder:
        base = load_settings(root / "config.yaml")
        leagues = {key: LeagueCfg(name=key, sport=Sport.BASKETBALL if key.startswith("NBA") else Sport.SOCCER)
                   for key in ("EPL-SIM", "ISL-SIM", "NBA-SIM")}
        settings = base.model_copy(update={
            "leagues": leagues,
            "app": base.app.model_copy(update={"data_dir": folder}),
        })
        service = LiveService(settings, ledger=Ledger(f"sqlite:///{Path(folder, 'l.db').as_posix()}"),
                              now=lambda: now)
        for key in leagues:
            matches = [
                m if m.kickoff + timedelta(hours=3) <= now else m.model_copy(update={"home_score": None,
                                                                                    "away_score": None})
                for m in dataset.matches if m.league == key
            ]
            service.history.save(LeagueData(league=key, updated_at=now, matches=matches))
        for match in dataset.matches:
            # Liga Indonesia sengaja tanpa odds, agar lembar "Isi Odds" terlihat seperti pemakaian asli.
            if match.league != "ISL-SIM" and now < match.kickoff <= now + timedelta(days=2):
                quote = next(q for q in dataset.quotes[match.match_id] if q.kind == "decision")
                service.set_odds(match.match_id, quote.home, quote.draw, quote.away)
                service.ledger.add_news(s for s in dataset.signals.get(match.match_id, []) if s.as_of <= now)
        data = service.picks(days=2, record=True)
        data["info"]["note"] = NOTE
        write_picks_workbook(args.out, data["rows"], data["odds_needed"], data["skipped"], data["info"],
                             settings.app.timezone)
        service.ledger.engine.dispose()
    print(f"{len(data['rows'])} pilihan, {len(data['skipped'])} dilewati -> {args.out}")


if __name__ == "__main__":
    main()
