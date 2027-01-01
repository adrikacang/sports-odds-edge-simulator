"""Riwayat hasil dan jadwal per liga, disimpan di data/history/<LIGA>.json.

Sumber (semua gratis dan resmi/terbuka):
- EPL : GitHub datasets/football-datasets (musim lalu) + API Fantasy Premier League (jadwal & skor musim ini)
- ISL : TheSportsDB (kunci publik gratis "123", dibatasi 30 permintaan/menit)
- NBA : balldontlie (butuh BALLDONTLIE_API_KEY gratis, 5 permintaan/menit)
- Semua: data/history/<LIGA>.csv opsional (date,home_team,away_team,home_score,away_score) untuk impor manual.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from ..common.config import LeagueCfg, Settings
from ..common.locks import file_lock
from ..common.logging import get_logger
from ..common.schemas import Match, Sport, to_utc
from ..common.teams import canonical_team, make_match_id, slug
from .http import Fetch, SourceError, http_fetch

log = get_logger("data.history")

DATASETS_URL = "https://raw.githubusercontent.com/datasets/football-datasets/main/datasets/{name}/season-{season}.csv"
FPL_FIXTURES_URL = "https://fantasy.premierleague.com/api/fixtures/"
FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
OPENFOOTBALL_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{file}.json"
THESPORTSDB_URL = "https://www.thesportsdb.com/api/v1/json/{key}/eventsround.php"
BALLDONTLIE_URL = "https://api.balldontlie.io/v1/games"
_SAFE_KEY = re.compile(r"[A-Za-z0-9_-]+")  # kode liga dipakai sebagai nama berkas


class LeagueData(BaseModel):
    league: str
    updated_at: datetime | None = None
    note: str | None = None
    matches: list[Match] = []


def season_start_year(sport: Sport, moment: datetime) -> int:
    """Musim dimulai Agustus (sepak bola) atau Oktober (NBA)."""
    first_month = 7 if sport is Sport.SOCCER else 9
    return moment.year if moment.month >= first_month else moment.year - 1


def merge_matches(*groups: list[Match]) -> list[Match]:
    """Gabungkan laga dari beberapa sumber; grup belakangan menang.

    Laga sama = tim sama dan selisih waktu dalam toleransi cabang olahraga (sepak bola 36 jam, basket 12 jam).
    """
    by_pair: dict[tuple[str, str], list[Match]] = {}
    for group in groups:
        for match in group:
            entries = by_pair.setdefault((slug(match.home_team), slug(match.away_team)), [])
            for i, old in enumerate(entries):
                gap = abs(old.kickoff - match.kickoff)
                if gap <= match.sport.fixture_tolerance:
                    update = {}
                    if not match.finished and old.finished and gap <= timedelta(hours=12):
                        update = {"home_score": old.home_score, "away_score": old.away_score}
                    entries[i] = match.model_copy(update=update) if update else match
                    break
            else:
                entries.append(match)
    return sorted((m for items in by_pair.values() for m in items), key=lambda m: (m.kickoff, m.match_id))


def make_match(league: str, sport: Sport, kickoff: datetime, home: str, away: str,
               home_score=None, away_score=None) -> Match:
    home, away = canonical_team(home, sport.value), canonical_team(away, sport.value)
    kickoff = to_utc(kickoff)
    return Match(
        match_id=make_match_id(league, kickoff, home, away), league=league, sport=sport, kickoff=kickoff,
        home_team=home, away_team=away, home_score=home_score, away_score=away_score,
    )


def _int(value) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    return int(float(value))


class HistoryStore:
    def __init__(
        self,
        settings: Settings,
        fetch: Fetch | None = None,
        now: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.settings = settings
        self.fetch = fetch or http_fetch
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.sleep = sleep
        self.folder = settings.data_path("history")
        self._memory: dict[str, tuple[float, LeagueData]] = {}

    # ---------- berkas ----------
    def path(self, league: str) -> Path:
        if not _SAFE_KEY.fullmatch(league):
            raise ValueError(f"kode liga tidak valid: {league!r}")
        return self.folder / f"{league}.json"

    def load(self, league: str) -> LeagueData:
        path = self.path(league)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return LeagueData(league=league)
        cached = self._memory.get(league)
        if cached and cached[0] == mtime:
            return cached[1]
        try:
            data = LeagueData.model_validate_json(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            log.warning("riwayat rusak", extra={"league": league, "error": str(exc)[:200]})
            return LeagueData(league=league, note="Berkas riwayat rusak; muat ulang data liga.")
        self._memory[league] = (mtime, data)
        return data

    def save(self, data: LeagueData) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.path(data.league)
        temp = path.with_suffix(".tmp")
        temp.write_text(data.model_dump_json(), encoding="utf-8")
        os.replace(temp, path)
        self._memory.pop(data.league, None)

    def _write_lock(self):
        """Baca-gabung-tulis riwayat harus bergantian, juga antarproses."""
        return file_lock(self.folder / ".lock")

    def record_result(self, match: Match) -> None:
        """Simpan skor (mis. input manual) agar ikut dipakai melatih model."""
        with self._write_lock():
            data = self.load(match.league)
            merged = merge_matches(data.matches, [match])
            self.save(data.model_copy(update={"matches": merged}))

    # ---------- penyegaran ----------
    def refresh(self, league: str) -> LeagueData:
        cfg = self.settings.leagues[league]
        old = self.load(league)
        errors: list[str] = []
        notes: list[str] = []
        groups: list[list[Match]] = []
        windows: list[tuple[datetime, datetime]] = []  # rentang jadwal yang diambil lengkap (basket)
        if cfg.datasets:
            groups.append(self._datasets(league, cfg, errors))
        if cfg.fpl:
            current = self._fpl(league, cfg, errors)
            if not current and cfg.openfootball:
                current = self._openfootball(league, cfg, errors)
            groups.append(current)
        elif cfg.thesportsdb_id and cfg.sport is Sport.SOCCER:
            groups.append(self._thesportsdb(league, cfg, old.matches, errors))
        if cfg.balldontlie:
            key = Settings.secret("BALLDONTLIE_API_KEY")
            if key:
                games, windows = self._balldontlie(league, cfg, key, old.matches, errors)
                groups.append(games)
            else:
                notes.append("Riwayat NBA butuh BALLDONTLIE_API_KEY (gratis) di .env, atau impor "
                             f"data/history/{league}.csv.")
        fresh = [m for group in groups for m in group]  # dari sumber jadwal (tanpa impor manual)
        groups.append(self._manual_csv(league, cfg, errors))

        fetched_any = any(groups)
        if errors and not fetched_any:
            raise SourceError("; ".join(errors[:3]))
        notes += errors[:3]
        with self._write_lock():
            latest = self.load(league)  # skor yang dicatat selagi mengunduh tidak boleh hilang
            kept = self._drop_ghosts(cfg, latest.matches, fresh, windows)
            data = LeagueData(
                league=league,
                updated_at=self.now() if fetched_any else latest.updated_at,
                note=" ".join(notes) or None,
                matches=merge_matches(kept, *groups),
            )
            self.save(data)
        matches = data.matches
        log.info("riwayat diperbarui", extra={"league": league, "matches": len(matches), "errors": len(errors)})
        return data

    @staticmethod
    def _drop_ghosts(cfg: LeagueCfg, current: list[Match], fresh: list[Match],
                     windows: list[tuple[datetime, datetime]]) -> list[Match]:
        """Buang jadwal lama yang belum selesai bila sumber sudah memindahkannya (mencegah laga hantu)."""
        if cfg.sport is Sport.SOCCER:  # tiap pasangan kandang-tandang bertemu sekali per musim
            def key(m: Match):
                return slug(m.home_team), slug(m.away_team), season_start_year(m.sport, m.kickoff)

            moved = {key(m) for m in fresh}
            return [m for m in current if m.finished or key(m) not in moved]
        return [m for m in current
                if m.finished or not any(start <= m.kickoff <= end for start, end in windows)]

    def _get(self, url: str, errors: list[str], pause: float = 0, retry_after: float = 65,
             **kwargs) -> str | None:
        """Unduh; bila ditolak karena batas kecepatan (HTTP 429), tunggu lalu coba lagi (maks 3x)."""
        for attempt in range(3):
            wait = pause if attempt == 0 else retry_after
            if wait:
                self.sleep(wait)
            try:
                return self.fetch(url, **kwargs).text
            except SourceError as exc:
                if "HTTP 429" not in str(exc) or attempt == 2:
                    secret = Settings.secret("THESPORTSDB_KEY")
                    message = str(exc).replace(secret, "***") if secret else str(exc)
                    if message not in errors:
                        errors.append(message)
                    return None

    def _datasets(self, league: str, cfg: LeagueCfg, errors: list[str]) -> list[Match]:
        matches: list[Match] = []
        current = season_start_year(cfg.sport, self.now())
        for year in cfg.history_seasons:
            season = f"{year % 100:02d}{(year + 1) % 100:02d}"
            cache = self.folder / "cache" / f"{league}-{season}.csv"
            if year < current and cache.is_file():  # musim selesai: cukup sekali unduh
                text = cache.read_text(encoding="utf-8")
            else:
                text = self._get(DATASETS_URL.format(name=cfg.datasets, season=season), errors)
                if text is None:
                    continue
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(text, encoding="utf-8")
            for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
                try:
                    day = datetime.fromisoformat(row["Date"]).replace(hour=15, tzinfo=timezone.utc)
                    matches.append(make_match(league, cfg.sport, day, row["HomeTeam"], row["AwayTeam"],
                                              _int(row["FTHG"]), _int(row["FTAG"])))
                except (KeyError, ValueError):
                    continue
        return matches

    def _fpl(self, league: str, cfg: LeagueCfg, errors: list[str]) -> list[Match]:
        boot = self._get(FPL_BOOTSTRAP_URL, errors)
        fixtures = self._get(FPL_FIXTURES_URL, errors) if boot else None
        if not fixtures:
            return []
        try:
            names = {t["id"]: t["name"] for t in json.loads(boot)["teams"]}
            matches = []
            for item in json.loads(fixtures):
                if not item.get("kickoff_time"):
                    continue
                done = item.get("finished") or item.get("finished_provisional")
                matches.append(make_match(
                    league, cfg.sport, datetime.fromisoformat(item["kickoff_time"].replace("Z", "+00:00")),
                    names[item["team_h"]], names[item["team_a"]],
                    item.get("team_h_score") if done else None,
                    item.get("team_a_score") if done else None,
                ))
            return matches
        except (KeyError, ValueError, TypeError) as exc:
            errors.append(f"format data FPL berubah: {exc}")
            return []

    def _openfootball(self, league: str, cfg: LeagueCfg, errors: list[str]) -> list[Match]:
        year = season_start_year(cfg.sport, self.now())
        url = OPENFOOTBALL_URL.format(season=f"{year}-{(year + 1) % 100:02d}", file=cfg.openfootball)
        text = self._get(url, errors)
        if not text:
            return []
        london = ZoneInfo("Europe/London")  # waktu di openfootball adalah waktu setempat
        matches = []
        for item in json.loads(text).get("matches", []):
            try:
                local = datetime.fromisoformat(f"{item['date']}T{item.get('time') or '15:00'}").replace(tzinfo=london)
                score = (item.get("score") or {}).get("ft") or [None, None]
                matches.append(make_match(league, cfg.sport, local, item["team1"], item["team2"], *score))
            except (KeyError, ValueError, TypeError):
                continue
        return matches

    def _thesportsdb(self, league: str, cfg: LeagueCfg, known: list[Match], errors: list[str]) -> list[Match]:
        key = Settings.secret("THESPORTSDB_KEY") or "123"
        current = season_start_year(cfg.sport, self.now())
        matches: list[Match] = []
        for year in cfg.history_seasons:
            season = f"{year}-{year + 1}"
            cache = self.folder / "cache" / f"{league}-{season}.json"
            rounds: dict[str, list] = json.loads(cache.read_text(encoding="utf-8")) if cache.is_file() else {}
            if year < current and rounds.get("complete"):
                events = [e for r, item in rounds.items() if r != "complete" for e in item["events"]]
            else:
                events, empty, failed = [], 0, False
                for number in range(1, 47):
                    stored = rounds.get(str(number))
                    if stored is not None and not self._stale_round(stored):
                        items = stored["events"]
                    else:
                        # Batas gratis 30 permintaan/menit.
                        text = self._get(THESPORTSDB_URL.format(key=key), errors, pause=2.5,
                                         params={"id": cfg.thesportsdb_id, "s": season, "r": number})
                        if text is None:
                            failed = True
                            break
                        items = (json.loads(text) if text.strip() else {}).get("events") or []
                        rounds[str(number)] = {"at": self.now().isoformat(), "events": items}
                        cache.parent.mkdir(parents=True, exist_ok=True)
                        cache.write_text(json.dumps(rounds), encoding="utf-8")  # progres tidak hilang
                    events += items
                    empty = 0 if items else empty + 1
                    if empty >= 2:
                        break
                if year < current and not failed:
                    rounds["complete"] = True
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(rounds), encoding="utf-8")
            for event in events:
                match = self._sportsdb_match(league, cfg, event)
                if match:
                    matches.append(match)
        return matches

    def _stale_round(self, stored: dict) -> bool:
        """Perlu diunduh ulang? Ronde yang semua skornya sudah lama final tidak pernah diunduh lagi."""
        age = self.now() - datetime.fromisoformat(stored["at"])
        waiting = False
        for event in stored["events"]:
            if str(event.get("strPostponed", "")).lower() == "yes":
                continue
            day = datetime.fromisoformat(event["dateEvent"]).replace(tzinfo=timezone.utc)
            if _int(event.get("intHomeScore")) is None or self.now() - day <= timedelta(days=2):
                waiting = True
                if day <= self.now():
                    return age > timedelta(minutes=15)  # menunggu skor
        if not stored["events"] or waiting:
            return age > timedelta(hours=12)  # jadwal masih bisa berubah
        return False

    def _sportsdb_match(self, league: str, cfg: LeagueCfg, event: dict) -> Match | None:
        try:
            stamp = event.get("strTimestamp") or f"{event['dateEvent']}T{event.get('strTime') or '12:00:00'}"
            kickoff = to_utc(datetime.fromisoformat(stamp.replace("Z", "+00:00")))
            if str(event.get("strPostponed", "")).lower() == "yes":
                return None
            status = str(event.get("strStatus") or "").upper()
            home_score, away_score = _int(event.get("intHomeScore")), _int(event.get("intAwayScore"))
            final = status in {"FT", "AET", "PEN", "MATCH FINISHED"} or (
                not status and kickoff < self.now() - timedelta(hours=6))
            if not final:
                home_score = away_score = None
            return make_match(league, cfg.sport, kickoff, event["strHomeTeam"], event["strAwayTeam"],
                              home_score, away_score)
        except (KeyError, ValueError, TypeError):
            return None

    def _balldontlie(self, league: str, cfg: LeagueCfg, key: str, known: list[Match],
                     errors: list[str]) -> tuple[list[Match], list[tuple[datetime, datetime]]]:
        current = season_start_year(cfg.sport, self.now())
        matches: list[Match] = []
        windows: list[tuple[datetime, datetime]] = []
        requests = 0
        for year in cfg.history_seasons:
            marker = self.folder / "cache" / f"{league}-{year}.done"
            if year < current and marker.is_file():
                continue  # sudah tersimpan di riwayat
            params: dict = {"seasons[]": year, "per_page": 100}
            window = (datetime(year, 9, 1, tzinfo=timezone.utc), datetime(year + 1, 8, 31, tzinfo=timezone.utc))
            finished = [m.kickoff for m in known
                        if m.finished and season_start_year(cfg.sport, m.kickoff) == year]
            if year == current and finished:
                # Pembaruan bertahap, tanpa celah walau aplikasi lama tidak dibuka.
                start = min(self.now() - timedelta(days=10), max(finished) - timedelta(days=2))
                end = self.now() + timedelta(days=14)
                params["start_date"] = start.date().isoformat()
                params["end_date"] = end.date().isoformat()
                window = (start, end)
            complete = False
            while True:
                requests += 1
                text = self._get(BALLDONTLIE_URL, errors, pause=12.5 if requests > 5 else 0,
                                 headers={"Authorization": key}, params=params)
                if text is None:
                    break
                payload = json.loads(text)
                for game in payload.get("data", []):
                    match = self._balldontlie_match(league, cfg, game)
                    if match:
                        matches.append(match)
                cursor = (payload.get("meta") or {}).get("next_cursor")
                if not cursor:
                    complete = True
                    break
                params["cursor"] = cursor
            if complete:
                windows.append(window)
            if complete and year < current:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(self.now().isoformat(), encoding="utf-8")
        return matches, windows

    def _balldontlie_match(self, league: str, cfg: LeagueCfg, game: dict) -> Match | None:
        try:
            if game.get("postponed"):
                return None
            stamp = game.get("datetime")
            if stamp:
                kickoff = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            else:  # tanpa jam: anggap 19:30 waktu New York
                kickoff = datetime.fromisoformat(game["date"][:10]).replace(
                    hour=19, minute=30, tzinfo=ZoneInfo("America/New_York"))
            final = game.get("status_state") == "final" or str(game.get("status", "")).startswith("Final")
            return make_match(
                league, cfg.sport, kickoff, game["home_team"]["full_name"], game["visitor_team"]["full_name"],
                game.get("home_team_score") if final else None,
                game.get("visitor_team_score") if final else None,
            )
        except (KeyError, ValueError, TypeError):
            return None

    def _manual_csv(self, league: str, cfg: LeagueCfg, errors: list[str]) -> list[Match]:
        path = self.folder / f"{league}.csv"
        if not path.is_file():
            return []
        matches = []
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for line, row in enumerate(csv.DictReader(handle), start=2):
                try:
                    text = row["date"].strip()
                    kickoff = datetime.fromisoformat(text.replace("Z", "+00:00"))
                    if len(text) <= 10:
                        kickoff = kickoff.replace(hour=12)
                    matches.append(make_match(league, cfg.sport, kickoff, row["home_team"], row["away_team"],
                                              _int(row.get("home_score")), _int(row.get("away_score"))))
                except (KeyError, ValueError, TypeError):
                    errors.append(f"{path.name} baris {line} tidak valid")
        return matches
