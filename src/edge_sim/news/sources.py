"""Unduhan (dengan cache disk), FPL terstruktur, RSS/Atom, dan hasil pencarian berita."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import urllib.robotparser
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import httpx

from ..common.logging import get_logger
from ..common.teams import same_team

log = get_logger("news.sources")

FPL_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
Fetch = Callable[[str], str]  # fetch(url) -> isi teks; melempar exception bila gagal

_STALE_LIMIT = timedelta(hours=48)
_RETRY_AFTER = timedelta(minutes=5)


def http_fetch(user_agent: str, timeout: float = 20.0) -> Fetch:
    def fetch(url: str) -> str:
        response = httpx.get(
            url, headers={"User-Agent": user_agent}, timeout=timeout, follow_redirects=True
        )
        response.raise_for_status()
        return response.text

    return fetch


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_json(path: Path, data: dict) -> None:
    """Tulis atomik; kegagalan cache tidak boleh menghentikan pipeline."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("gagal menulis cache", extra={"path": str(path), "error": str(exc)})


class Downloader:
    """Satu unduhan per URL per `cache_hours`, dipakai bersama semua pertandingan."""

    def __init__(self, fetch: Fetch, cache_dir: Path, cache_hours: float, now: Callable[[], datetime]):
        self.fetch = fetch
        self.folder = cache_dir / "http"
        self.ttl = timedelta(hours=cache_hours)
        self.now = now
        self._failed: dict[str, tuple[datetime, str]] = {}

    def get(self, url: str, *, force: bool = False) -> tuple[str, bool, str | None]:
        """(isi, dari_cache, peringatan). Melempar RuntimeError bila tidak ada data sama sekali."""
        path = self.folder / f"{hashlib.sha256(url.encode()).hexdigest()}.json"
        cached = read_json(path)
        age = None
        if cached:
            try:
                age = self.now() - datetime.fromisoformat(cached["fetched_at"])
                body = str(cached["body"])
            except (KeyError, ValueError, TypeError):
                age = None
        if not force and age is not None and age < self.ttl:
            return body, True, None

        failed = self._failed.get(url)
        if not force and failed and self.now() - failed[0] < _RETRY_AFTER:
            error = failed[1]
        else:
            try:
                fresh = self.fetch(url)
            except Exception as exc:  # jaringan/HTTP apa pun
                error = f"gagal mengunduh {url}: {type(exc).__name__}: {exc}"
                self._failed[url] = (self.now(), error)
                log.warning("unduhan gagal", extra={"url": url, "error": str(exc)})
            else:
                self._failed.pop(url, None)
                write_json(path, {"url": url, "fetched_at": self.now().isoformat(), "body": fresh})
                return fresh, False, None
        if age is not None and age < _STALE_LIMIT:
            return body, True, f"{error} (memakai cache lama)"
        raise RuntimeError(error)


# ---------------------------------------------------------------- FPL


@dataclass
class TeamAvailability:
    absent_players: list[str]
    impact: float
    confidence: float = 0.8


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value.strip())
        except (ValueError, TypeError, IndexError):
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def fpl_availability(data: dict, team: str, now: datetime) -> TeamAvailability | None:
    """Dampak absen dihitung deterministik. None bila tim tidak ada di data FPL."""
    team_id = next((t["id"] for t in data.get("teams", []) if same_team(t["name"], team)), None)
    if team_id is None:
        return None
    squad = [p for p in data.get("elements", []) if p.get("team") == team_id]
    if not squad:
        return None
    total = sum(max(0, p.get("total_points") or 0) for p in squad)
    score = 0.0
    absent: list[tuple[float, float, int, str]] = []
    for player in squad:
        status = player.get("status")
        if status not in ("i", "d", "s"):  # a = tersedia; u/n diabaikan
            continue
        chance = player.get("chance_of_playing_next_round")
        weight = (0.5 if status == "d" else 1.0) if chance is None else 1 - chance / 100
        if weight <= 0:
            continue
        added = _parse_time(player.get("news_added"))
        recency = 1.0 if added and now - added <= timedelta(days=14) else 0.3
        points = max(0, player.get("total_points") or 0)
        share = weight * recency * (points / total if total else 0.0)
        score += share
        absent.append((share, weight, points, player["web_name"]))
    absent.sort(reverse=True)
    impact = round(-min(2.0, score / 0.08), 2) or 0.0  # hindari -0.0
    return TeamAvailability([row[3] for row in absent[:6]], impact)


# ---------------------------------------------------------------- RSS


@dataclass
class Article:
    title: str
    summary: str
    link: str
    published: datetime


def parse_feed(xml_text: str) -> list[Article]:
    """RSS 2.0 atau Atom. Item tanpa tanggal dibuang karena kebaruannya tak bisa dicek."""
    if "<!ENTITY" in xml_text:
        raise ValueError("feed memuat deklarasi ENTITY")
    root = ET.fromstring(xml_text.lstrip("\ufeff \r\n\t"))
    articles = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        for child in node:
            name = child.tag.rsplit("}", 1)[-1]
            value = "".join(child.itertext()).strip() or child.get("href", "")
            fields.setdefault(name, value)
        published = _parse_time(
            fields.get("pubDate") or fields.get("published") or fields.get("updated") or fields.get("date")
        )
        if not fields.get("title") or published is None:
            continue
        articles.append(
            Article(
                title=fields["title"],
                summary=fields.get("description") or fields.get("summary") or "",
                link=fields.get("link", ""),
                published=published,
            )
        )
    return articles


# ---------------------------------------------------------------- pencarian berita (Perplexity Search API)


def parse_results(data: dict) -> list[Article]:
    """Halaman daftar cedera sering tanpa tanggal terbit; untuk itu dipakai tanggal pembaruannya."""
    articles = []
    for item in data.get("results") or []:
        published = _parse_time(item.get("date") or item.get("last_updated"))
        if item.get("title") and published:
            articles.append(Article(item["title"], item.get("snippet") or "", item.get("url") or "", published))
    return articles


# ---------------------------------------------------------------- halaman artikel (opsional)


def robots_allows(downloader: Downloader, url: str, user_agent: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return False
    try:
        body, _, _ = downloader.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except RuntimeError as exc:
        # Tanpa robots.txt (404) berarti diizinkan; kegagalan lain dianggap dilarang.
        return bool(re.search(r"\b404\b", str(exc)))
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(body.splitlines())
    return parser.can_fetch(user_agent, url)
