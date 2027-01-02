"""Skor laga yang sedang berjalan, hanya untuk ditampilkan. Taruhan tetap dinilai dari skor akhir ("Cek skor").

Tidak memakai kredit The Odds API. Sumbernya sama dengan riwayat:
- EPL : API Fantasy Premier League, lengkap dengan menitnya
- Liga lain dan Liga Champions : TheSportsDB, satu permintaan per ronde, hanya menyebut babaknya
- NBA : balldontlie, lengkap dengan kuarter dan sisa waktunya
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from ..common.config import LeagueCfg, Settings
from ..common.logging import get_logger
from ..common.schemas import Match, Sport
from ..common.teams import slug
from .history import (
    BALLDONTLIE_URL, EXTRA_TIME, FPL_BOOTSTRAP_URL, FPL_FIXTURES_URL, NEW_YORK, SPORTSDB_GATE, THESPORTSDB_URL,
    HistoryStore, make_match, season_start_year,
)
from .http import SourceError

log = get_logger("data.live")

REFRESH_SECONDS = 60  # jeda minimum antarpermintaan untuk kelompok laga yang sama
_BLOCKED_SECONDS = 120  # setelah HTTP 429 tanpa Retry-After
_TIMEOUT = 10.0

SCHEDULED, FIRST, BREAK, SECOND = "scheduled", "first_half", "half_time", "second_half"
EXTRA, PLAYING, FINISHED, STOPPED = "extra_time", "playing", "finished", "stopped"

_SPORTSDB_PHASES = {
    "": SCHEDULED, "NS": SCHEDULED, "TBD": SCHEDULED, "NOT STARTED": SCHEDULED,
    "1H": FIRST, "HT": BREAK, "2H": SECOND, "ET": EXTRA, "BT": EXTRA, "P": EXTRA,
    "FT": FINISHED, "MATCH FINISHED": FINISHED, **{status: FINISHED for status in EXTRA_TIME},
    "INT": STOPPED, "SUSP": STOPPED, "ABD": STOPPED, "PST": STOPPED, "CANC": STOPPED,
}
_NBA_STATES = {"scheduled": SCHEDULED, "in_progress": PLAYING, "final": FINISHED}

# Menit nyata sejak kickoff, rata-rata: babak 1 = 45 + 3, jeda 15, babak 2 = 45 + 6. Hanya untuk perkiraan di layar.
_HALF_TIME_AT, _SECOND_HALF_AT, _ADDED = 48, 63, 6
_QUARTER = 12


@dataclass(frozen=True)
class LiveScore:
    match: Match  # tim dan kickoff menurut sumbernya
    phase: str
    home: int | None
    away: int | None
    source: str
    at: datetime  # kapan diambil
    minute: int | None = None  # menit resmi; None bila sumbernya tidak menyebut
    period: int | None = None  # kuarter basket, 5 ke atas berarti overtime
    clock: str | None = None  # sisa waktu kuarter itu, mis. "5:32"
    regulation: bool = True  # False: skornya sudah termasuk perpanjangan waktu sepak bola


def soccer_clock(phase: str, minute: int | None, elapsed: float) -> tuple[str, int | None, float | None]:
    """(babak, menit laga, perkiraan sisa menit sampai peluit akhir). `elapsed` = menit sejak jadwal kickoff.

    Sisa None pada menit 90: tinggal waktu tambahan, yang panjangnya tidak diketahui.
    """
    second_half = 45 + _ADDED
    if phase == PLAYING:  # sumbernya tidak menyebut babak, atau tidak ada data langsung sama sekali
        phase = FIRST if elapsed < _HALF_TIME_AT else BREAK if elapsed < _SECOND_HALF_AT else SECOND
    if phase == FIRST:
        played = minute - 1 if minute else min(max(elapsed, 0), _HALF_TIME_AT)
        return phase, minute or min(int(played) + 1, 45), _SECOND_HALF_AT - played + second_half
    if phase == BREAK:
        return phase, None, min(max(_SECOND_HALF_AT - elapsed, 0), _SECOND_HALF_AT - _HALF_TIME_AT) + second_half
    if phase == SECOND:
        played = minute - 46 if minute else max(elapsed - _SECOND_HALF_AT, 0)
        minute = minute or min(46 + int(played), 90)
        return phase, minute, second_half - played if minute < 90 else None
    return phase, None, None


def basketball_left(period: int | None, clock: str | None) -> int | None:
    """Sisa waktu main (menit, dibulatkan ke atas), bukan waktu nyata: jam basket sering berhenti."""
    if not period:
        return None
    found = re.fullmatch(r"(\d{1,2}):(\d{2})", clock or "")
    seconds = int(found[1]) * 60 + int(found[2]) if found else 0
    return max(4 - period, 0) * _QUARTER + -(-seconds // 60)


class LiveScores:
    def __init__(self, history: HistoryStore):
        self.history = history
        self.settings = history.settings
        self.now = history.now
        self._lock = threading.Lock()
        self._groups: dict[str, tuple[datetime, list[LiveScore], str | None]] = {}  # kunci: (berlaku sampai, skor, kendala)
        self._rounds: dict[str, int] = {}
        self._fpl_season: tuple[datetime, dict[int, str], int] | None = None  # (berlaku sampai, nama tim, gameweek)

    def find(self, matches: Iterable[Match]) -> tuple[dict[str, LiveScore], list[str]]:
        """(skor per match_id, kendala). Laga yang tidak punya data langsung tidak ada di hasilnya."""
        found: dict[str, LiveScore] = {}
        errors: list[str] = []
        with self._lock:  # beberapa tab browser cukup satu permintaan
            for match in matches:
                scores, error = self._group(match)
                if error and error not in errors:
                    errors.append(error)
                same = [s for s in scores if slug(s.match.home_team) == slug(match.home_team)
                        and slug(s.match.away_team) == slug(match.away_team)
                        and abs(s.match.kickoff - match.kickoff) <= match.sport.fixture_tolerance]
                if same:
                    found[match.match_id] = min(same, key=lambda s: abs(s.match.kickoff - match.kickoff))
        return found, errors

    # ---------- satu permintaan untuk sekelompok laga ----------
    def _group(self, match: Match) -> tuple[list[LiveScore], str | None]:
        cfg = self.settings.leagues.get(match.league)
        if cfg is None:
            return [], None
        league = match.league
        if cfg.fpl:
            key, load = league, lambda: self._fpl(league, cfg)
        elif cfg.balldontlie:
            token = Settings.secret("BALLDONTLIE_API_KEY")
            if not token:
                return [], None
            day = match.kickoff.astimezone(NEW_YORK).date().isoformat()
            key, load = f"{league}:{day}", lambda: self._balldontlie(league, cfg, token, day)
        else:
            number = self._round(match, cfg)
            if number is None:
                return [], None
            season = self._season(match)
            key, load = f"{league}:{season}:{number}", lambda: self._sportsdb(league, cfg, season, number)

        now = self.now()
        until, scores, error = self._groups.get(key, (now, [], None))
        if now < until:
            return scores, error
        wait, error = REFRESH_SECONDS, None
        try:
            scores = load()
        except SourceError as exc:
            if "HTTP 429" in str(exc):
                wait = exc.retry_after or _BLOCKED_SECONDS
            error = f"Skor langsung {cfg.name}: {self._masked(str(exc))}"
        except (KeyError, ValueError, TypeError, AttributeError, StopIteration) as exc:
            error = f"Skor langsung {cfg.name}: format datanya berubah ({type(exc).__name__})"
        if error:  # skor terakhir tetap ditampilkan
            log.warning("skor langsung gagal", extra={"league": league, "error": error})
        self._groups[key] = now + timedelta(seconds=wait), scores, error
        return scores, error

    @staticmethod
    def _masked(message: str) -> str:
        secret = Settings.secret("THESPORTSDB_KEY")
        return message.replace(secret, "***") if secret else message

    def _json(self, url: str, **kwargs):
        text = self.history.fetch(url, timeout=_TIMEOUT, **kwargs).text
        return json.loads(text) if text.strip() else {}

    # ---------- EPL ----------
    def _fpl(self, league: str, cfg: LeagueCfg) -> list[LiveScore]:
        now = self.now()
        if self._fpl_season is None or now >= self._fpl_season[0]:
            # Gameweek berganti 90 menit sebelum laga pertamanya, jadi data berumur sejam pasti sudah benar saat kickoff.
            boot = self._json(FPL_BOOTSTRAP_URL)
            current = next(e["id"] for e in boot["events"] if e["is_current"])
            self._fpl_season = now + timedelta(hours=1), {t["id"]: t["name"] for t in boot["teams"]}, current
        _, names, current = self._fpl_season
        scores = []
        for item in self._json(FPL_FIXTURES_URL, params={"event": current}):
            if not item.get("kickoff_time"):
                continue  # ditunda
            match = make_match(league, cfg.sport, datetime.fromisoformat(item["kickoff_time"].replace("Z", "+00:00")),
                               names[item["team_h"]], names[item["team_a"]])
            minute = item.get("minutes") or None
            if item.get("finished") or item.get("finished_provisional"):
                phase = FINISHED
            elif not item.get("started"):
                phase = SCHEDULED
            elif minute and minute > 45:
                phase = SECOND
            elif minute == 45 and now - match.kickoff > timedelta(minutes=_HALF_TIME_AT):
                phase = BREAK
            else:
                phase = FIRST if minute else PLAYING
            scores.append(LiveScore(match, phase, item.get("team_h_score"), item.get("team_a_score"), "FPL", now, minute))
        return scores

    # ---------- TheSportsDB ----------
    @staticmethod
    def _season(match: Match) -> str:
        year = season_start_year(match.sport, match.kickoff)
        return f"{year}-{year + 1}"

    def _round(self, match: Match, cfg: LeagueCfg) -> int | None:
        """Nomor ronde laga ini, dari jadwal yang sudah tersimpan."""
        if match.match_id in self._rounds:
            return self._rounds[match.match_id]
        path = self.history.folder / "cache" / f"{match.league}-{self._season(match)}.json"
        try:
            rounds = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        for number, stored in rounds.items():
            for event in stored["events"] if isinstance(stored, dict) else ():
                known = self.history.sportsdb_match(match.league, cfg, event)
                if known and slug(known.home_team) == slug(match.home_team) \
                        and slug(known.away_team) == slug(match.away_team) \
                        and abs(known.kickoff - match.kickoff) <= match.sport.fixture_tolerance:
                    self._rounds[match.match_id] = int(number)
                    return int(number)
        return None

    def _sportsdb(self, league: str, cfg: LeagueCfg, season: str, number: int) -> list[LiveScore]:
        if not SPORTSDB_GATE.acquire(blocking=False):
            raise SourceError("menunggu pemuatan data liga selesai")
        try:
            data = self._json(THESPORTSDB_URL.format(key=Settings.secret("THESPORTSDB_KEY") or "123"),
                              params={"id": cfg.thesportsdb_id, "s": season, "r": number})
        finally:
            SPORTSDB_GATE.release()
        scores = []
        for event in data.get("events") or []:
            match = self.history.sportsdb_match(league, cfg, event)
            if match is None:
                continue
            status = str(event.get("strStatus") or "").upper()
            home, away = (None if event.get(key) in (None, "") else int(event[key])
                          for key in ("intHomeScore", "intAwayScore"))
            phase = _SPORTSDB_PHASES.get(status, PLAYING)
            if phase == SCHEDULED and home is not None:
                phase = PLAYING  # skor sudah diisi, statusnya belum
            scores.append(LiveScore(match, phase, home, away, "TheSportsDB", self.now(),
                                    regulation=phase != EXTRA and status not in EXTRA_TIME))
        return scores

    # ---------- NBA ----------
    def _balldontlie(self, league: str, cfg: LeagueCfg, token: str, day: str) -> list[LiveScore]:
        data = self._json(BALLDONTLIE_URL, headers={"Authorization": token}, params={"dates[]": day, "per_page": 100})
        scores = []
        for game in data["data"]:
            match = self.history.balldontlie_match(league, cfg, game)
            if match is None:
                continue
            status = str(game.get("status") or "")
            phase = FINISHED if status.startswith("Final") else _NBA_STATES.get(game.get("status_state"), STOPPED)
            if phase == PLAYING and status.lower().startswith("half"):
                phase = BREAK
            clock = re.search(r"\d{1,2}:\d{2}", str(game.get("time") or ""))
            started = phase != SCHEDULED
            scores.append(LiveScore(
                match, phase, game.get("home_team_score") if started else None,
                game.get("visitor_team_score") if started else None, "balldontlie", self.now(),
                period=game.get("period") or None, clock=clock[0] if clock and phase == PLAYING else None))
        return scores


def live_state(match: Match, score: LiveScore | None, now: datetime) -> dict:
    """Keadaan satu laga yang jadwalnya sudah lewat: skor, babak, menit, dan sisa waktunya.

    Sepak bola: `ends_at` = perkiraan peluit akhir. Basket: `remaining_minutes` = sisa waktu main.
    """
    phase = score.phase if score else PLAYING
    minute = left = ends_at = None
    if match.sport is Sport.SOCCER:
        phase, minute, rest = soccer_clock(phase, score.minute if score else None,
                                           (now - match.kickoff).total_seconds() / 60)
        ends_at = None if rest is None else now + timedelta(minutes=rest)
    elif score and phase in (PLAYING, BREAK):
        left = basketball_left(score.period, score.clock)
    return {
        "phase": phase, "home_score": score.home if score else None, "away_score": score.away if score else None,
        "minute": minute, "minute_official": bool(score and score.minute), "ends_at": ends_at, "remaining_minutes": left,
        "period": score.period if score else None, "clock": score.clock if score else None,
        "source": score.source if score else None,
    }
