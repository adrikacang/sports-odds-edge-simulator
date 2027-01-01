"""Uji prediksi juara pada dua musim format baru (2024/25 dan 2025/26), dilihat dari beberapa tanggal.

Pada tiap tanggal, model hanya melihat laga yang sudah selesai. Duel babak gugur baru dianggap diketahui setelah leg
pertamanya dimainkan, jadi undian yang sudah ada tetapi belum dimainkan belum dipakai (sedikit merugikan model).

    python scripts/validate_champion.py

Butuh data Liga Champions dan liga pendukungnya: python -m edge_sim refresh --league UCL
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from edge_sim.live.service import LiveService  # noqa: E402
from edge_sim.models.cross_league import CrossLeagueModel  # noqa: E402
from edge_sim.tournament.champions_league import ROUNDS, forecast, read_season  # noqa: E402

DATES = {  # tahun awal musim -> (tahun setelahnya, bulan, hari)
    "sebelum laga pertama": (0, 9, 10), "1 Januari": (1, 1, 1), "fase liga selesai": (1, 2, 5),
    "16 besar selesai": (1, 3, 25), "perempat final selesai": (1, 4, 20), "menjelang final": (1, 5, 20),
}


class Equal:
    """Pembanding: semua klub sama kuat, jadi hanya klasemen dan bagan yang berpengaruh."""

    def rating_draws(self, teams, n, rng):
        draws = np.zeros((n, 2 + 2 * len(teams)))
        draws[:, 0], draws[:, 1] = np.log(1.35), 0.2
        return draws


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    service = LiveService()
    cfg = service.league("UCL")
    data = {key: service.history.load(key) for key in ("UCL", *cfg.strength_leagues)}
    countries = service._countries(data)
    european = {key for key in data if service.settings.league_cfg(key).cup}
    pool = [m for item in data.values() for m in item.matches if m.finished]
    losses: dict[str, list[tuple[float, float]]] = {}
    for start in (2024, 2025):
        everything = data["UCL"].matches
        final = {row["team"]: row for row in forecast(Equal(), read_season(everything, start), 10)}
        print(f"\nMusim {start}/{start + 1 - 2000}. Juara: {read_season(everything, start).champion}")
        for label, (later, month, day) in DATES.items():
            now = datetime(start + later, month, day, tzinfo=timezone.utc)
            league_end = datetime(start + 1, 2, 1, tzinfo=timezone.utc)
            known = [m if m.kickoff < now else
                     m.model_copy(update={"home_score": None, "away_score": None, "winner": None})
                     for m in everything if m.kickoff < max(now, league_end)]
            model = CrossLeagueModel(service.settings.model.cross_league, countries, european,
                                     service.settings.model.history_days)
            model.fit([m for m in pool if m.kickoff + timedelta(hours=3) < now], now)
            season = read_season(known, start)
            rows, flat = forecast(model, season), {r["team"]: r for r in forecast(Equal(), season)}
            place = next(i for i, r in enumerate(rows, 1) if final[r["team"]]["p_title"] == 1)
            champion = rows[place - 1]
            top = ", ".join(f"{r['team']} {r['p_title']:.0%}" for r in rows[:4])
            print(f"  {label:<24} {champion['team']} peringkat {place:>2} ({champion['p_title']:.1%}) | {top}")
            for row in rows:
                for key in ROUNDS[1:]:
                    actual = final[row["team"]][key]
                    losses.setdefault(label, []).append(((row[key] - actual) ** 2, (flat[row["team"]][key] - actual) ** 2))
    print("\nBrier rata-rata semua babak (lebih kecil lebih baik): model / semua klub dianggap sama kuat")
    for label, pairs in losses.items():
        model, flat = np.mean(pairs, axis=0)
        print(f"  {label:<24} {model:.4f} / {flat:.4f}")


if __name__ == "__main__":
    main()
