"""Riwayat hasil dan jadwal per liga, disimpan di data/history/<LIGA>.json.

Sumber (semua gratis dan resmi/terbuka):
- EPL : openfootball/football.json (musim lalu, CC0) + API Fantasy Premier League (musim ini)
- Championship, La Liga : openfootball (musim lalu) + TheSportsDB (musim ini)
- Liga Champions dan liga pendukungnya : openfootball (musim lalu) + TheSportsDB (musim ini)
- ISL : TheSportsDB (kunci publik gratis "123")
- NBA : balldontlie (butuh BALLDONTLIE_API_KEY gratis, 5 permintaan/menit)
- Semua: data/history/<LIGA>.csv opsional (date,home_team,away_team,home_score,away_score) untuk impor manual.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from ..common.config import LeagueCfg, Settings
from ..common.locks import file_lock
from ..common.logging import get_logger
from ..common.schemas import Match, Sport, to_utc
from ..common.teams import COUNTRY_CODES, canonical_team, make_match_id, slug
from .http import Fetch, SourceError, http_fetch

log = get_logger("data.history")

FPL_FIXTURES_URL = "https://fantasy.premierleague.com/api/fixtures/"
FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
OPENFOOTBALL_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{file}.json"
OPENFOOTBALL_CUP_URL = "https://raw.githubusercontent.com/openfootball/champions-league/master/{season}/{file}.txt"
THESPORTSDB_URL = "https://www.thesportsdb.com/api/v1/json/{key}/eventsround.php"
BALLDONTLIE_URL = "https://api.balldontlie.io/v1/games"
_NEW_YORK = ZoneInfo("America/New_York")
_SAFE_KEY = re.compile(r"[A-Za-z0-9_-]+")  # kode liga dipakai sebagai nama berkas
# TheSportsDB menulis batas 30 permintaan/menit, tetapi permintaan ke-13 dalam semenit sudah diblokir 2 menit.
_SPORTSDB_PAUSE = 5.5
_SPORTSDB_GATE = threading.Lock()  # batas itu berlaku untuk semua liga sekaligus
_STRENGTH_MAX_AGE = timedelta(days=3)  # kekuatan klub berubah pelan, jadi liga pendukung cukup disegarkan sesekali

# Kompetisi UEFA di TheSportsDB: ronde 1-8 (kualifikasi dan fase liga), lalu kode khusus tiap babak gugur.
# Tanggal (bulan, hari) = paling awal jadwal babak itu bisa ada, di tahun kedua musim.
_LEAGUE_ROUNDS = range(1, 9)
_KNOCKOUT_ROUNDS = {32: (1, 28), 16: (2, 25), 125: (3, 15), 150: (4, 12), 200: (5, 4)}
_FINAL_ROUND = "200"
_EXTRA_TIME = {"AET", "AP", "PEN"}  # selesai lewat perpanjangan waktu atau adu penalti
_KNOCKOUT_MONTHS = range(2, 7)  # babak gugur: Februari sampai Juni


class LeagueData(BaseModel):
    league: str
    updated_at: datetime | None = None
    note: str | None = None
    matches: list[Match] = []
    postponed: list[tuple[str, str, int]] = []  # laga tunda tanpa tanggal baru (lihat `pairing`)
    countries: dict[str, str] = {}  # negara klub (kode tiga huruf), untuk kompetisi antarnegara


def season_start_year(sport: Sport, moment: datetime) -> int:
    """Musim dimulai Agustus (sepak bola) atau Oktober (NBA)."""
    first_month = 7 if sport is Sport.SOCCER else 9
    return moment.year if moment.month >= first_month else moment.year - 1


def _merge(old: Match, new: Match, gap: timedelta) -> Match:
    """`new` menang, tetapi skor, tempat netral, dan pemenang duel yang sudah tercatat tidak hilang."""
    update: dict = {"neutral": True} if old.neutral else {}
    score = old.home_score, old.away_score
    if old.finished and not new.finished and gap <= timedelta(hours=12):
        update |= {"home_score": old.home_score, "away_score": old.away_score, "winner": old.winner}
    elif old.winner and not new.winner and score == (new.home_score, new.away_score):
        update["winner"] = old.winner
    return new.model_copy(update=update) if update else new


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
                    entries[i] = _merge(old, match, gap)
                    break
            else:
                entries.append(match)
    return sorted(_drop_mirrored(by_pair), key=lambda m: (m.kickoff, m.match_id))


def _drop_mirrored(by_pair: dict[tuple[str, str], list[Match]]) -> list[Match]:
    """Satu laga yang tercatat dua kali dengan tuan rumah tertukar (A v B dan B v A pada waktu sama) disimpan satu.

    Yang dipilih: yang ada skornya, lalu yang membuat tiap klub hanya sekali menjamu lawannya dalam semusim.
    """
    def hosting(match: Match) -> tuple[str, str, int]:
        return slug(match.home_team), slug(match.away_team), season_start_year(match.sport, match.kickoff)

    kept = {id(m): m for items in by_pair.values() for m in items}
    hosted = Counter(hosting(m) for m in kept.values())
    twins = [(a, b) for (home, away), items in by_pair.items() if home < away for a in items
             for b in by_pair.get((away, home), []) if abs(a.kickoff - b.kickoff) <= timedelta(hours=3)]
    for pair in sorted(twins, key=lambda pair: (pair[0].finished == pair[1].finished, pair[0].kickoff)):  # yang pasti dulu
        if all(id(m) in kept for m in pair):
            wrong = min(pair, key=lambda m: (m.finished, -hosted[hosting(m)]))
            hosted[hosting(wrong)] -= 1
            del kept[id(wrong)]
    return list(kept.values())


def make_match(league: str, sport: Sport, kickoff: datetime, home: str, away: str,
               home_score=None, away_score=None) -> Match:
    home, away = canonical_team(home, sport.value), canonical_team(away, sport.value)
    kickoff = to_utc(kickoff)
    # Tanggal laga NBA memakai waktu New York: dua laga kandang beruntun bisa jatuh pada tanggal UTC yang sama.
    day = kickoff.astimezone(_NEW_YORK) if sport is Sport.BASKETBALL else kickoff
    return Match(
        match_id=make_match_id(league, day, home, away), league=league, sport=sport, kickoff=kickoff,
        home_team=home, away_team=away, home_score=home_score, away_score=away_score,
    )


def pairing(home: str, away: str, season: int) -> tuple[str, str, int]:
    """Kunci laga yang tetap walau jadwalnya pindah: pasangan kandang-tandang hanya sekali per `season_part`."""
    return slug(home), slug(away), season


def season_part(sport: Sport, moment: datetime, cup: bool = False) -> int:
    """Musim, dengan tanda minus untuk babak gugur piala: pasangan dari fase liga bisa bertemu lagi di sana."""
    year = season_start_year(sport, moment)
    return -year if cup and moment.month in _KNOCKOUT_MONTHS else year


def fixture_key(match: Match, cup: bool = False) -> tuple[str, str, int]:
    return pairing(match.home_team, match.away_team, season_part(match.sport, match.kickoff, cup))


def _int(value) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    return int(float(value))


def _postponed(event: dict) -> bool:
    """Laga TheSportsDB yang ditunda: tanggal yang tertera tidak berlaku lagi."""
    return str(event.get("strPostponed", "")).lower() == "yes" and _int(event.get("intHomeScore")) is None


_CUP_DATE = re.compile(r"^\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) ([A-Z][a-z]{2}) (\d{1,2})(?: (\d{4}))?\s*$")
_CUP_MATCH = re.compile(
    r"^\s+(?:(\d{1,2})[:.](\d{2})\s+)?(\S.*?) \(([A-Z]{3})\)\s+v\s+(\S.*?) \(([A-Z]{3})\)\s*(.*?)\s*$")
_MONTHS = {name: i for i, name in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), start=1)}


def parse_cup_score(text: str) -> tuple[int | None, int | None, str | None]:
    """(gol kandang, gol tamu, yang lolos bila lewat 90 menit). Contoh: "4-3 pen. 1-1 a.e.t. (1-1, 0-1)"."""
    extra = re.search(r"(\d+)-(\d+) a\.e\.t\. \((\d+)-(\d+)", text)
    if not extra:
        plain = re.match(r"(\d+)-(\d+)(?: \(\d+-\d+\))?$", text)
        return (int(plain[1]), int(plain[2]), None) if plain else (None, None, None)
    full_home, full_away, home, away = (int(value) for value in extra.groups())
    shootout = re.match(r"(\d+)-(\d+) pen\.", text)
    # Pada menit ke-90 agregat imbang, jadi yang mencetak lebih banyak di perpanjangan waktu (atau penalti) lolos.
    lead = (int(shootout[1]) - int(shootout[2])) if shootout else (full_home - home) - (full_away - away)
    return home, away, "home" if lead > 0 else "away" if lead < 0 else None


def parse_cup_text(text: str, league: str, zone: ZoneInfo) -> tuple[list[Match], dict[str, str], int]:
    """Berkas openfootball/champions-league. Return (laga, negara tiap klub, jumlah baris laga yang tidak terbaca)."""
    matches: list[Match] = []
    countries: dict[str, str] = {}
    year = month = day = 0
    hour, minute, final, bad = 20, 0, False, 0
    for line in text.splitlines():
        if line.startswith("\u25aa"):  # judul babak
            final = line.split(",")[-1].strip(" \u25aa").lower() == "final"
            continue
        if found := _CUP_DATE.match(line):
            previous, month, day = month, _MONTHS[found[1]], int(found[2])
            year = int(found[3]) if found[3] else year + (month < previous)
            continue
        if " v " not in line or line.startswith("#"):
            continue
        found = _CUP_MATCH.match(line)
        if not found or not year:
            bad += 1
            continue
        if found[1]:
            hour, minute = int(found[1]), int(found[2])
        home_score, away_score, winner = parse_cup_score(found[7])
        match = make_match(league, Sport.SOCCER, datetime(year, month, day, hour, minute, tzinfo=zone),
                           found[3], found[5], home_score, away_score)
        matches.append(match.model_copy(update={"winner": winner, "neutral": final}))
        countries[match.home_team], countries[match.away_team] = found[4], found[6]
    return matches, countries, bad


def regulation_score(full: tuple[int, int], first_leg: tuple[int, int] | None) -> tuple[int, int] | None:
    """Skor menit ke-90 dari skor sesudah perpanjangan waktu.

    Perpanjangan hanya ada bila agregat imbang, jadi selisih gol pada menit ke-90 diketahui dari leg pertama
    (`first_leg` = gol tuan rumah leg itu, gol tamunya). Jumlah golnya dianggap sebanyak mungkin.
    """
    gap = first_leg[0] - first_leg[1] if first_leg else 0  # tuan rumah leg kedua unggul sebanyak ini pada menit ke-90
    home = min(full[0], full[1] + gap)
    away = home - gap
    return (home, away) if home >= 0 and away >= 0 else None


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
    def refresh(self, league: str, strength: bool = True) -> LeagueData:
        """Muat ulang satu liga. `strength=False` melewati liga pendukung model antarliga (mis. saat cek skor)."""
        cfg = self.settings.league_cfg(league)
        old = self.load(league)
        errors: list[str] = []
        notes: list[str] = []
        groups: list[list[Match]] = []
        windows: list[tuple[datetime, datetime]] = []  # rentang jadwal yang diambil lengkap (basket)
        undated: set[tuple[str, str, int]] = set()  # laga tunda yang belum punya tanggal baru
        countries: dict[str, str] = {}
        current = season_start_year(cfg.sport, self.now())
        years = [current] if cfg.openfootball else list(cfg.history_seasons)
        if cfg.openfootball:  # musim yang sudah selesai
            groups.append([m for year in cfg.history_seasons if year < current
                           for m in self._openfootball(league, cfg, year, errors)])
        if cfg.openfootball_cup:
            past = {year: self._openfootball_cup(league, cfg, year, errors, countries)
                    for year in cfg.history_seasons if year < current}
            groups += past.values()
            years = [year for year, found in past.items() if not found] + [current]  # sisanya dari TheSportsDB
        # Musim berjalan: FPL, lalu TheSportsDB. openfootball terakhir karena sering tertinggal berbulan-bulan.
        season = self._fpl(league, cfg, errors, undated) if cfg.fpl else []
        if not season and cfg.thesportsdb_id and cfg.sport is Sport.SOCCER:
            season = self._thesportsdb(league, cfg, years, errors, undated, countries)
        if not season and cfg.openfootball:
            season = self._openfootball(league, cfg, current, errors)
        groups.append(season)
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
        if strength:
            notes += self._refresh_strength(cfg)

        fetched_any = any(groups)
        if errors and not fetched_any:
            raise SourceError("; ".join(errors[:3]))
        notes += errors[:3]
        with self._write_lock():
            latest = self.load(league)  # skor yang dicatat selagi mengunduh tidak boleh hilang
            dated = {fixture_key(m, cfg.cup) for m in fresh}
            postponed = (set(latest.postponed) | undated) - dated
            kept = self._drop_ghosts(cfg, latest.matches, dated | postponed, windows)
            data = LeagueData(
                league=league,
                updated_at=self.now() if fetched_any else latest.updated_at,
                note=" ".join(notes) or None,
                matches=merge_matches(kept, *groups),
                postponed=sorted(postponed),
                countries={**latest.countries, **countries},
            )
            self.save(data)
        matches = data.matches
        log.info("riwayat diperbarui", extra={"league": league, "matches": len(matches), "errors": len(errors)})
        return data

    @staticmethod
    def _drop_ghosts(cfg: LeagueCfg, current: list[Match], moved: set[tuple[str, str, int]],
                     windows: list[tuple[datetime, datetime]]) -> list[Match]:
        """Buang jadwal lama yang belum selesai bila sumber memindahkan atau menundanya (mencegah laga hantu)."""
        if cfg.sport is Sport.SOCCER:
            return [m for m in current if m.finished or fixture_key(m, cfg.cup) not in moved]
        return [m for m in current
                if m.finished or not any(start <= m.kickoff <= end for start, end in windows)]

    def _refresh_strength(self, cfg: LeagueCfg) -> list[str]:
        """Segarkan liga pendukung yang datanya sudah lama. Satu sumber gagal tidak menghentikan yang lain."""
        problems = []
        for key in cfg.strength_leagues:
            updated = self.load(key).updated_at
            if updated and self.now() - updated < _STRENGTH_MAX_AGE:
                continue
            try:
                self.refresh(key)
            except SourceError as exc:
                problems.append(f"{self.settings.league_cfg(key).name}: {exc}")
        return problems

    def _get(self, url: str, errors: list[str], pause: float = 0, **kwargs) -> str | None:
        """Unduh; bila ditolak karena batas kecepatan (HTTP 429), tunggu selama diminta server (maks 3x)."""
        wait = pause
        for attempt in range(3):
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
                wait = min(exc.retry_after or 65, 300) + 1

    def _fpl(self, league: str, cfg: LeagueCfg, errors: list[str],
             undated: set[tuple[str, str, int]]) -> list[Match]:
        boot = self._get(FPL_BOOTSTRAP_URL, errors)
        fixtures = self._get(FPL_FIXTURES_URL, errors) if boot else None
        if not fixtures:
            return []
        try:
            names = {t["id"]: t["name"] for t in json.loads(boot)["teams"]}
            matches = []
            for item in json.loads(fixtures):
                if not item.get("kickoff_time"):  # ditunda
                    undated.add(pairing(names[item["team_h"]], names[item["team_a"]],
                                        season_start_year(cfg.sport, self.now())))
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

    def _openfootball(self, league: str, cfg: LeagueCfg, year: int, errors: list[str]) -> list[Match]:
        season = f"{year}-{(year + 1) % 100:02d}"
        cache = self.folder / "cache" / f"{league}-{season}-openfootball.json"
        if cache.is_file():
            text = cache.read_text(encoding="utf-8")
        else:
            text = self._get(OPENFOOTBALL_URL.format(season=season, file=cfg.openfootball), errors)
            if not text:
                return []
        try:
            items = json.loads(text)["matches"]
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"format data openfootball {season} berubah: {exc}")
            return []
        zone = ZoneInfo(cfg.openfootball_timezone)
        matches, complete = [], True
        for item in items:
            try:
                score = item.get("score") or [None, None]  # 0-0 ditulis [0, 0], lainnya {"ft": [...]}
                if isinstance(score, dict):
                    score = score.get("ft") or [None, None]
                if score[0] is None and not item.get("time"):
                    complete = False
                    continue  # jam belum ditetapkan: kickoff tebakan bisa meloloskan taruhan setelah laga mulai
                local = datetime.fromisoformat(f"{item['date']}T{item.get('time') or '15:00'}").replace(tzinfo=zone)
                match = make_match(league, cfg.sport, local, item["team1"], item["team2"], *score)
            except (KeyError, ValueError, TypeError):
                continue
            complete = complete and match.finished
            matches.append(match)
        # Musim yang sudah selesai dan lengkap cukup diunduh sekali.
        if matches and complete and year < season_start_year(cfg.sport, self.now()) and not cache.is_file():
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(text, encoding="utf-8")
        return matches

    def _openfootball_cup(self, league: str, cfg: LeagueCfg, year: int, errors: list[str],
                          countries: dict[str, str]) -> list[Match]:
        """Musim lalu dari openfootball/champions-league. Kosong bila berkas utamanya belum ada."""
        season = f"{year}-{(year + 1) % 100:02d}"
        if (self.folder / "cache" / f"{league}-{year}-{year + 1}.json").is_file():
            return []  # musim ini sudah diambil dari TheSportsDB
        matches: list[Match] = []
        for file in cfg.openfootball_cup:
            cache = self.folder / "cache" / f"{league}-{season}-{file}.txt"
            missing: list[str] = []
            text = cache.read_text(encoding="utf-8") if cache.is_file() else self._get(
                OPENFOOTBALL_CUP_URL.format(season=season, file=file), missing)
            if text is None:
                errors += [e for e in missing if "HTTP 404" not in e]
                if file == cfg.openfootball_cup[0]:
                    return []
                continue
            found, origin, bad = parse_cup_text(text, league, ZoneInfo(cfg.openfootball_timezone))
            if bad > len(found) // 20:
                errors.append(f"format data openfootball {file} {season} berubah: {bad} baris tidak terbaca")
            matches += found
            countries.update(origin)
            if found and not cache.is_file():  # musim yang sudah selesai cukup diunduh sekali
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(text, encoding="utf-8")
        return matches

    def _round_numbers(self, cfg: LeagueCfg, year: int) -> list[int]:
        if not cfg.cup:
            return list(range(1, 47))
        today = self.now().date()
        return [*_LEAGUE_ROUNDS, *(number for number, (month, day) in _KNOCKOUT_ROUNDS.items()
                                   if (today.year, today.month, today.day) >= (year + 1, month, day))]

    def _thesportsdb(self, league: str, cfg: LeagueCfg, years: list[int], errors: list[str],
                     undated: set[tuple[str, str, int]], countries: dict[str, str]) -> list[Match]:
        key = Settings.secret("THESPORTSDB_KEY") or "123"
        current = season_start_year(cfg.sport, self.now())
        results_only = league in self.settings.support_leagues and not cfg.cup
        matches: list[Match] = []
        for year in years:
            season = f"{year}-{year + 1}"
            cache = self.folder / "cache" / f"{league}-{season}.json"
            rounds: dict[str, list] = json.loads(cache.read_text(encoding="utf-8")) if cache.is_file() else {}
            if year < current and rounds.get("complete"):
                events = [e for r, item in rounds.items() if r != "complete" for e in item["events"]]
            else:
                events, empty, failed = [], 0, False
                for number in self._round_numbers(cfg, year):
                    stored = rounds.get(str(number))
                    if stored is not None and not self._stale_round(stored, number):
                        items = stored["events"]
                    else:
                        with _SPORTSDB_GATE:
                            text = self._get(THESPORTSDB_URL.format(key=key), errors, pause=_SPORTSDB_PAUSE,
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
                    if empty >= 2 and not cfg.cup:
                        break
                    if results_only and items and all(
                            e["dateEvent"] > self.now().date().isoformat() for e in items if not _postponed(e)):
                        break  # liga pendukung hanya butuh hasil, bukan jadwal ronde mendatang
                if year < current and not failed:
                    rounds["complete"] = True
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(rounds), encoding="utf-8")
            season_matches: list[tuple[Match, dict]] = []
            for event in events:
                if _postponed(event):
                    day = datetime.fromisoformat(event["dateEvent"])
                    undated.add(pairing(str(event.get("strHomeTeam")), str(event.get("strAwayTeam")),
                                        season_part(cfg.sport, day, cfg.cup)))
                    continue
                match = self._sportsdb_match(league, cfg, event)
                if match:
                    season_matches.append((match, event))
            if cfg.cup:
                self._sportsdb_countries(season_matches, countries)
                matches += self._cup_results(season_matches)
            else:
                matches += [match for match, _ in season_matches]
        return matches

    @staticmethod
    def _sportsdb_countries(items: list[tuple[Match, dict]], countries: dict[str, str]) -> None:
        """Negara klub = negara stadion kandangnya. Kode dari openfootball lebih dipercaya (klub Ukraina main di luar)."""
        seen: dict[str, Counter] = {}
        for match, event in items:
            code = COUNTRY_CODES.get(str(event.get("strCountry") or ""))
            if code and not match.neutral:
                seen.setdefault(match.home_team, Counter())[code] += 1
        for team, codes in seen.items():
            countries.setdefault(team, codes.most_common(1)[0][0])

    @staticmethod
    def _cup_results(items: list[tuple[Match, dict]]) -> list[Match]:
        """TheSportsDB mencatat skor sesudah perpanjangan waktu; ubah ke skor 90 menit dan catat siapa yang lolos."""
        results = []
        for match, event in items:
            if str(event.get("strStatus") or "").upper() not in _EXTRA_TIME or not match.finished:
                results.append(match)
                continue
            first = next((m for m, _ in items if m.finished and slug(m.home_team) == slug(match.away_team)
                          and slug(m.away_team) == slug(match.home_team)
                          and timedelta(0) < match.kickoff - m.kickoff <= timedelta(days=22)), None)
            leg = (first.home_score, first.away_score) if first else None
            full = (match.home_score, match.away_score)
            lead = full[0] - full[1] - (leg[0] - leg[1] if leg else 0)
            if not lead:
                lead = (_int(event.get("intHomeScoreExtra")) or 0) - (_int(event.get("intAwayScoreExtra")) or 0)
            score = regulation_score(full, leg) if match.neutral or leg else None
            if score is None:
                log.warning("skor 90 menit tidak bisa dipastikan", extra={"match": match.match_id, "score": full})
            home, away = score or (None, None)  # lebih baik diisi manual daripada dinilai salah
            results.append(match.model_copy(update={
                "home_score": home, "away_score": away,
                "winner": "home" if lead > 0 else "away" if lead < 0 else None}))
        return results

    def _stale_round(self, stored: dict, number: int) -> bool:
        """Perlu diunduh ulang? Ronde yang semua skornya sudah lama final tidak pernah diunduh lagi.

        Kuota gratis sempit: makin jauh laganya makin jarang dicek, dan ronde yang jauh kedaluwarsa bergiliran.
        """
        age = self.now() - datetime.fromisoformat(stored["at"])
        limits = [] if stored["events"] else [timedelta(days=3)]
        upcoming: list[datetime] = []
        for event in stored["events"]:
            if _postponed(event):
                limits.append(timedelta(days=3))  # menunggu tanggal baru
                continue
            day = datetime.fromisoformat(event["dateEvent"]).replace(tzinfo=timezone.utc)
            if _int(event.get("intHomeScore")) is None or self.now() - day <= timedelta(days=2):
                if day <= self.now():
                    return age > timedelta(minutes=15)  # menunggu skor
                upcoming.append(day)
        if upcoming:
            distance = min(upcoming) - self.now()
            if distance <= timedelta(days=7):
                limits.append(timedelta(hours=12))  # jam kickoff masih bisa berubah
            else:
                limits.append(timedelta(days=3 if distance <= timedelta(days=30) else 5 + number % 5))
        return bool(limits) and age > min(limits)

    def _sportsdb_match(self, league: str, cfg: LeagueCfg, event: dict) -> Match | None:
        try:
            stamp = event.get("strTimestamp") or f"{event['dateEvent']}T{event.get('strTime') or '12:00:00'}"
            kickoff = to_utc(datetime.fromisoformat(stamp.replace("Z", "+00:00")))
            status = str(event.get("strStatus") or "").upper()
            home_score, away_score = _int(event.get("intHomeScore")), _int(event.get("intAwayScore"))
            final = status in {"FT", "MATCH FINISHED"} | _EXTRA_TIME or (
                not status and kickoff < self.now() - timedelta(hours=6))
            if not final:
                home_score = away_score = None
            match = make_match(league, cfg.sport, kickoff, event["strHomeTeam"], event["strAwayTeam"],
                               home_score, away_score)
            if cfg.cup and str(event.get("intRound")) == _FINAL_ROUND:
                match = match.model_copy(update={"neutral": True})
            return match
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
                text = self._get(BALLDONTLIE_URL, errors, pause=12.5 if requests > 1 else 0,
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
                    hour=19, minute=30, tzinfo=_NEW_YORK)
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
