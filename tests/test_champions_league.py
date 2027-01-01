"""Peringkat, bagan, dan simulasi juara Liga Champions, diuji terhadap musim 2025/26 yang sungguhan.

Data: openfootball/champions-league (CC0).
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from edge_sim.data_sources.history import parse_cup_text
from edge_sim.tournament.champions_league import ROUNDS, forecast, rank, read_season, simulate, table
from helpers import ROOT

MATCHES = parse_cup_text((ROOT / "tests/data/ucl-2025-26.txt").read_text(encoding="utf-8"), "UCL",
                         ZoneInfo("Europe/Paris"))[0]
PSG = "Paris Saint-Germain"


class Equal:
    """Semua klub sama kuat, jadi hasil simulasi hanya ditentukan aturan turnamen."""

    def rating_draws(self, teams, n, rng):
        draws = np.zeros((n, 2 + 2 * len(teams)))
        draws[:, 0], draws[:, 1] = np.log(1.3), 0.2
        return draws


def as_of(year, month, day):
    """Musim seperti terlihat pada tanggal itu: laga fase liga sudah terjadwal, duel berikutnya belum diketahui."""
    now = datetime(year, month, day, tzinfo=timezone.utc)
    seen = [m if m.kickoff < now else m.model_copy(update={"home_score": None, "away_score": None, "winner": None})
            for m in MATCHES if m.kickoff < now or m.kickoff < datetime(2026, 2, 1, tzinfo=timezone.utc)]
    return read_season(seen, 2025)


def chances(season, simulations=4000):
    values = simulate(Equal(), season, simulations)
    return {key: dict(zip(season.teams, values[key])) for key in ROUNDS}


def test_final_league_table_matches_uefa():
    rows = table(read_season(MATCHES, 2025))
    assert [(r["team"], r["points"]) for r in rows[:9]] == [
        ("Arsenal", 24), ("Bayern Munich", 21), ("Liverpool", 18), ("Tottenham Hotspur", 17), ("Barcelona", 16),
        ("Chelsea", 16), ("Sporting CP", 16), ("Manchester City", 16), ("Real Madrid", 15)]
    assert [r["team"] for r in rows[22:25]] == ["Bod\u00f8/Glimt", "Benfica", "Marseille"]  # batas lolos ke playoff
    assert {r["played"] for r in rows} == {8}


def test_finished_season_follows_the_real_bracket():
    season = read_season(MATCHES, 2025)
    assert season.stage() == ("done", "Turnamen selesai") and season.champion == PSG
    result = chances(season, 50)
    reached = {key: {team for team, p in result[key].items() if p == 1} for key in ROUNDS}
    assert reached["p_sf"] == {PSG, "Arsenal", "Bayern Munich", "Atl\u00e9tico Madrid"}
    assert reached["p_final"] == {PSG, "Arsenal"} and reached["p_title"] == {PSG}
    assert [sum(result[key].values()) for key in ROUNDS] == [8, 16, 8, 4, 2, 1], "tidak ada hasil yang diacak lagi"


def test_places_are_always_filled():
    season = as_of(2026, 1, 1)
    assert season.stage() == ("league", "Fase liga: 108 dari 144 laga selesai")
    result = chances(season)
    assert [round(sum(result[key].values()), 9) for key in ROUNDS] == [8, 16, 8, 4, 2, 1]
    for team in season.teams:  # peluang tidak mungkin naik di babak yang lebih jauh
        path = [result[key][team] for key in ROUNDS[1:]]
        assert path == sorted(path, reverse=True)


def test_league_rank_decides_who_still_plays():
    season = as_of(2026, 2, 2)  # fase liga selesai, undian belum diketahui
    assert season.stage()[0] == "playoff"
    order = [r["team"] for r in table(season)]
    result = chances(season)
    assert all(result["p_r16"][team] == 1 for team in order[:8])
    assert all(0.3 < result["p_r16"][team] < 0.7 for team in order[8:24])
    assert all(result["p_r16"][team] == 0 for team in order[24:])


def test_first_leg_result_counts():
    season = as_of(2026, 5, 1)  # semifinal leg pertama: PSG 5-4 Bayern, Atletico 1-1 Arsenal
    assert season.stage() == ("sf", "Semifinal: 0 dari 2 duel selesai")
    result = chances(season)
    assert result["p_final"][PSG] > 0.6 > result["p_final"]["Arsenal"] > 0.5  # Arsenal menjamu leg kedua
    assert sum(result["p_title"].values()) == pytest.approx(1)


def test_final_on_neutral_ground_is_even_for_equal_teams():
    season = as_of(2026, 5, 20)
    assert season.stage() == ("final", "Final belum dimainkan")
    result = chances(season, 20_000)
    assert result["p_title"][PSG] == pytest.approx(0.5, abs=0.02)
    assert result["p_title"][PSG] + result["p_title"]["Arsenal"] == pytest.approx(1)


def test_tie_breakers_in_order():
    """Poin, selisih gol, jumlah gol, gol tandang, jumlah menang: urutan Pasal 18."""
    home, away = np.array([0, 1, 2, 3]), np.array([3, 2, 0, 1])

    def order(*scores):
        goals = np.array([scores])
        return rank(home, away, goals[:, :, 0], goals[:, :, 1], teams=4)[0][0].tolist()

    assert order((3, 0), (1, 0), (0, 0), (0, 0))[:2] == [0, 1]  # selisih gol
    assert order((2, 1), (1, 0), (0, 0), (0, 0))[:2] == [0, 1]  # jumlah gol
    assert order((1, 1), (1, 1), (0, 0), (0, 0)) == [2, 3, 0, 1]  # gol tandang


def test_forecast_rows_are_sorted_and_carry_fair_odds():
    rows = forecast(Equal(), as_of(2026, 1, 1), 2000)
    assert len(rows) == 36
    assert [r["p_title"] for r in rows] == sorted((r["p_title"] for r in rows), reverse=True)
    for row in rows:
        assert row["fair_odds"] == (pytest.approx(1 / row["p_title"]) if row["p_title"] else None)


def test_incomplete_schedule_is_refused():
    with pytest.raises(ValueError, match="belum lengkap"):
        read_season(MATCHES[:100], 2025)
