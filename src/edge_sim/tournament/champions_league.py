"""Simulasi Liga Champions (format fase liga sejak 2024/25): peluang tiap klub mencapai tiap babak dan menjadi juara.

Aturan: Regulations of the UEFA Champions League 2026/27, Pasal 17-22 dan Annex B
(https://documents.uefa.com/r/Regulations-of-the-UEFA-Champions-League-2026/27).
- Fase liga: 36 klub, masing-masing 8 laga. Peringkat 1-8 langsung ke 16 besar, 9-24 ke playoff, sisanya gugur.
- Bagan tetap: 1/2 bertemu pemenang 15/16 v 17/18, 3/4 pemenang 13/14 v 19/20, 5/6 pemenang 11/12 v 21/22, dan
  7/8 pemenang 9/10 v 23/24. Undian hanya menentukan siapa dari tiap pasangan dan di sisi bagan mana.
- Dua leg, unggulan menjamu leg kedua. Agregat imbang: perpanjangan 30 menit, lalu penalti. Final satu laga, netral.

Yang sudah terjadi (hasil, undian, leg pertama) dipakai apa adanya; sisanya disimulasikan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

import numpy as np

from ..common.schemas import Match
from ..common.teams import slug
from ..data_sources.history import season_start_year

LEAGUE_MATCHES = 144
TEAMS = 36
ROUNDS = ("p_top8", "p_r16", "p_qf", "p_sf", "p_final", "p_title")
_STAGES = (("playoff", "Playoff", 8), ("r16", "Babak 16 besar", 8), ("qf", "Perempat final", 4),
           ("sf", "Semifinal", 2), ("final", "Final", 1))


@dataclass(frozen=True)
class Tie:
    """Duel babak gugur yang pasangannya sudah diketahui. `first` menjamu leg pertama."""

    first: int
    second: int
    leg1: tuple[int, int] | None = None  # gol tuan rumah, gol tamu
    leg2: tuple[int, int] | None = None
    winner: int | None = None


@dataclass
class Season:
    start_year: int
    teams: list[str]
    league: list[Match]
    knockout: list[Match] = field(default_factory=list)
    ties: list[Tie] = field(default_factory=list)
    champion: str | None = None

    @property
    def label(self) -> str:
        return f"{self.start_year}/{(self.start_year + 1) % 100:02d}"

    @property
    def played(self) -> int:
        return sum(m.finished for m in self.league)

    def stage(self) -> tuple[str, str]:
        if self.played < len(self.league):
            return "league", f"Fase liga: {self.played} dari {len(self.league)} laga selesai"
        done = sum(t.winner is not None for t in self.ties) + (self.champion is not None)
        for key, name, size in _STAGES:
            if done < size:
                return key, f"{name}: {done} dari {size} duel selesai" if size > 1 else f"{name} belum dimainkan"
            done -= size
        return "done", "Turnamen selesai"


def read_season(matches: Iterable[Match], start_year: int) -> Season:
    """Pisahkan fase liga (September-Januari) dan babak gugur (Februari-Juni) satu musim."""
    mine = sorted((m for m in matches if season_start_year(m.sport, m.kickoff) == start_year), key=lambda m: m.kickoff)
    league = [m for m in mine if m.kickoff.month >= 9 or m.kickoff.month == 1]
    teams = sorted({m.home_team for m in league} | {m.away_team for m in league})
    if len(league) != LEAGUE_MATCHES or len(teams) != TEAMS:
        raise ValueError(f"Jadwal fase liga {start_year}/{(start_year + 1) % 100:02d} belum lengkap: {len(league)} dari "
                         f"{LEAGUE_MATCHES} laga, {len(teams)} dari {TEAMS} klub. Muat ulang data liganya.")
    index = {slug(team): i for i, team in enumerate(teams)}
    season = Season(start_year, teams, league,
                    [m for m in mine if 2 <= m.kickoff.month <= 6
                     and slug(m.home_team) in index and slug(m.away_team) in index])
    pairs: dict[frozenset, list[Match]] = {}
    for match in season.knockout:
        if match.neutral:
            if match.finished:
                side = match.winner or match.result
                season.champion = {"home": match.home_team, "away": match.away_team}.get(side)
            continue
        pairs.setdefault(frozenset((index[slug(match.home_team)], index[slug(match.away_team)])), []).append(match)
    for legs in pairs.values():
        season.ties.append(_tie(legs, index))
    return season


def _tie(legs: list[Match], index: dict[str, int]) -> Tie:
    home, away = index[slug(legs[0].home_team)], index[slug(legs[0].away_team)]
    scores = [(m.home_score, m.away_score) if m.finished else None for m in legs[:2]] + [None]
    winner = None
    if len(legs) > 1 and legs[1].winner:  # lewat perpanjangan waktu atau penalti
        winner = away if legs[1].winner == "home" else home
    elif scores[0] and scores[1]:
        lead = scores[1][0] + scores[0][1] - scores[1][1] - scores[0][0]  # unggul tuan rumah leg kedua
        winner = away if lead > 0 else home if lead < 0 else None
    return Tie(home, away, scores[0], scores[1], winner)


def rank(home: np.ndarray, away: np.ndarray, home_goals: np.ndarray, away_goals: np.ndarray,
         teams: int = TEAMS) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Peringkat fase liga untuk banyak skenario sekaligus (Pasal 18 a-h). Gol berbentuk (skenario, laga).

    Return (urutan klub dari peringkat 1, poin tiap klub, selisih gol tiap klub). Kartu dan koefisien klub (i-j) tidak
    tersedia; bila semuanya sama, urutan abjad yang dipakai.
    """
    at_home, at_away = np.eye(teams)[home], np.eye(teams)[away]  # (laga, klub)
    home_goals, away_goals = home_goals.astype(float), away_goals.astype(float)
    won, lost, drawn = home_goals > away_goals, home_goals < away_goals, home_goals == away_goals
    points = (3.0 * won + drawn) @ at_home + (3.0 * lost + drawn) @ at_away
    scored = home_goals @ at_home + away_goals @ at_away
    difference = scored - away_goals @ at_home - home_goals @ at_away
    met = at_home.T @ at_away + at_away.T @ at_home
    criteria = (  # (nilai, pergeseran agar tidak negatif, batas atas)
        (points, 0, 32), (difference, 128, 256), (scored, 0, 128), (away_goals @ at_away, 0, 128),
        (1.0 * won @ at_home + 1.0 * lost @ at_away, 0, 16), (1.0 * lost @ at_away, 0, 8),
        (points @ met, 0, 256), (difference @ met, 512, 1024), (scored @ met, 0, 1024),
    )
    key = np.zeros(points.shape, dtype=np.int64)
    for value, shift, size in criteria:
        key = key * size + np.clip(np.rint(value) + shift, 0, size - 1).astype(np.int64)
    return np.argsort(-key, axis=1, kind="stable"), points, difference


def table(season: Season) -> list[dict]:
    """Klasemen fase liga saat ini dari laga yang sudah selesai."""
    done = [m for m in season.league if m.finished]
    index = {slug(team): i for i, team in enumerate(season.teams)}
    home = np.array([index[slug(m.home_team)] for m in done], dtype=int)
    away = np.array([index[slug(m.away_team)] for m in done], dtype=int)
    order, points, difference = rank(home, away, np.array([[m.home_score for m in done]], dtype=float).reshape(1, -1),
                                     np.array([[m.away_score for m in done]], dtype=float).reshape(1, -1))
    played = np.bincount(np.concatenate([home, away]), minlength=TEAMS)
    return [{"team": season.teams[i], "rank": place, "played": int(played[i]), "points": int(points[0, i]),
             "goal_diff": int(difference[0, i])} for place, i in enumerate(order[0], start=1)]


def simulate(model, season: Season, simulations: int = 20_000, seed: int = 2027) -> dict[str, np.ndarray]:
    """Peluang tiap klub (urutan `season.teams`) mencapai tiap babak.

    Tiap skenario memakai contoh kekuatan klub yang berbeda (`model.rating_draws`), jadi ketidakpastian rating ikut
    terhitung dan favorit tidak dibuat terlalu yakin.
    """
    rng = np.random.default_rng(seed)
    n, row = simulations, np.arange(simulations)
    draws = model.rating_draws(season.teams, n, rng)
    base, ground = draws[:, 0], draws[:, 1]
    attack, defence = draws[:, 2:2 + TEAMS], draws[:, 2 + TEAMS:]

    def rate(team, opponent, at_home: bool = False, minutes: float = 90):
        value = base + attack[row, team] - defence[row, opponent] + (ground if at_home else 0.0)
        return np.exp(value) * minutes / 90

    # ---------- fase liga
    index = {slug(team): i for i, team in enumerate(season.teams)}
    home = np.array([index[slug(m.home_team)] for m in season.league])
    away = np.array([index[slug(m.away_team)] for m in season.league])
    home_goals, away_goals = np.zeros((n, len(home)), dtype=np.int64), np.zeros((n, len(home)), dtype=np.int64)
    for j, match in enumerate(season.league):
        if match.finished:
            home_goals[:, j], away_goals[:, j] = match.home_score, match.away_score
        else:
            home_goals[:, j] = rng.poisson(rate(home[j], away[j], at_home=True))
            away_goals[:, j] = rng.poisson(rate(away[j], home[j]))
    order, _, _ = rank(home, away, home_goals, away_goals)

    # ---------- babak gugur
    met = np.zeros((TEAMS, TEAMS), dtype=bool)  # pasangan yang sudah diketahui dari undian
    for tie in season.ties:
        met[tie.first, tie.second] = met[tie.second, tie.first] = True

    def extra_time(lead, host, guest, neutral: bool = False):
        """Agregat imbang: perpanjangan 30 menit, lalu penalti 50:50. `lead` dihitung dari sisi `host`."""
        goals = rng.poisson(rate(host, guest, not neutral, 30)) - rng.poisson(rate(guest, host, False, 30))
        lead = np.where(lead == 0, goals, lead)
        return np.where(lead == 0, np.where(rng.random(n) < 0.5, 1, -1), lead)

    def duel(first, second):
        """`first` menjamu leg pertama, `second` menjamu leg kedua. Return klub yang lolos."""
        first, second = first.copy(), second.copy()
        known = []
        for tie in season.ties:
            mask = ((first == tie.first) & (second == tie.second)) | ((first == tie.second) & (second == tie.first))
            if mask.any():
                first[mask], second[mask] = tie.first, tie.second
                known.append((mask, tie))
        first_1, second_1 = rng.poisson(rate(first, second, at_home=True)), rng.poisson(rate(second, first))
        second_2, first_2 = rng.poisson(rate(second, first, at_home=True)), rng.poisson(rate(first, second))
        for mask, tie in known:
            if tie.leg1:
                first_1[mask], second_1[mask] = tie.leg1
            if tie.leg2:
                second_2[mask], first_2[mask] = tie.leg2
        lead = extra_time(second_1 + second_2 - first_1 - first_2, second, first)
        winner = np.where(lead > 0, second, first)
        for mask, tie in known:
            if tie.winner is not None:
                winner[mask] = tie.winner
        return winner

    def drawn(a0, a1, b0, b1):
        """Lawan `a0` dan `a1` menurut undian: (b0, b1) atau terbalik. Acak bila undiannya belum ada."""
        swap = np.where(met[a0, b0] | met[a1, b1], False,
                        np.where(met[a0, b1] | met[a1, b0], True, rng.random(n) < 0.5))
        return np.where(swap, b1, b0), np.where(swap, b0, b1)

    reached = {key: np.zeros(TEAMS) for key in ROUNDS}

    def count(key: str, *groups) -> None:
        for group in groups:
            reached[key] += np.bincount(group, minlength=TEAMS)

    sides = []  # pemenang 16 besar tiap bagian bagan: (sisi perak, sisi biru)
    for part in range(4):  # unggulan 1/2, 3/4, 5/6, 7/8
        top = order[:, 2 * part], order[:, 2 * part + 1]
        seeded = order[:, 14 - 2 * part], order[:, 15 - 2 * part]
        unseeded = order[:, 16 + 2 * part], order[:, 17 + 2 * part]
        opponents = drawn(*seeded, *unseeded)
        through = [duel(opponents[i], seeded[i]) for i in (0, 1)]
        count("p_top8", *top)
        count("p_r16", *top, *through)
        opponents = drawn(*top, *through)
        last8 = [duel(opponents[i], top[i]) for i in (0, 1)]
        count("p_qf", *last8)
        flip = rng.random(n) < 0.5
        sides.append((np.where(flip, last8[1], last8[0]), np.where(flip, last8[0], last8[1])))

    def aligned(left, right):
        """Samakan sisi bagan `right` dengan `left` bila undian atau jadwal berikutnya sudah diketahui."""
        swap = met[left[0], right[1]] | met[left[1], right[0]]
        return np.where(swap, right[1], right[0]), np.where(swap, right[0], right[1])

    # 5/6 v 3/4 dan 7/8 v 1/2 di sisi yang sama; unggulan lebih tinggi menjamu leg kedua.
    upper_seeds, lower_seeds = aligned(sides[2], sides[1]), aligned(sides[3], sides[0])
    upper = [duel(sides[2][s], upper_seeds[s]) for s in (0, 1)]
    lower = [duel(sides[3][s], lower_seeds[s]) for s in (0, 1)]
    count("p_sf", *upper, *lower)
    lower = aligned(upper, lower)
    finalists = [duel(upper[s], lower[s]) for s in (0, 1)]
    count("p_final", *finalists)
    lead = rng.poisson(rate(*finalists)) - rng.poisson(rate(*finalists[::-1]))
    winner = np.where(extra_time(lead, *finalists, neutral=True) > 0, *finalists)
    if season.champion:
        winner = np.full(n, index[slug(season.champion)])
    count("p_title", winner)
    return {key: value / n for key, value in reached.items()}


def forecast(model, season: Season, simulations: int = 20_000, seed: int = 2027) -> list[dict]:
    """Klasemen plus peluang tiap klub, urut dari peluang juara tertinggi."""
    chances = simulate(model, season, simulations, seed)
    index = {team: i for i, team in enumerate(season.teams)}
    rows = []
    for row in table(season):
        values = {key: float(chances[key][index[row["team"]]]) for key in ROUNDS}
        rows.append({**row, **values, "fair_odds": 1 / values["p_title"] if values["p_title"] else None})
    return sorted(rows, key=lambda r: (-r["p_title"], -r["p_final"], r["rank"]))


def current_season(now: datetime) -> int:
    return now.year if now.month >= 7 else now.year - 1
