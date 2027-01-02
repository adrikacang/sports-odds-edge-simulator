"""Harness News Agent: data terstruktur dulu, lalu RSS dan pencarian tersaring, LLM hanya bila perlu."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from ..common.config import LeagueCfg, Settings, get_settings
from ..common.logging import get_logger
from ..common.schemas import Match, NewsSignal, Sentiment, to_utc
from . import llm as llm_mod
from . import sentiment
from .sources import (
    FPL_URL,
    Article,
    Downloader,
    Fetch,
    fpl_availability,
    http_fetch,
    parse_feed,
    parse_results,
    read_json,
    robots_allows,
    write_json,
)
from .trim import build_text, focus, fold, keyword_paragraphs, relevant_articles

log = get_logger("news.harness")

BUDGET_ERROR = "anggaran token harian habis"
SEARCH_LIMIT_ERROR = "batas pencarian berita harian habis"
SENTIMENT_LIMIT_ERROR = "batas cek sentimen harian habis"
_usage_lock = threading.Lock()


class NewsRunResult(BaseModel):
    signals: list[NewsSignal] = []
    llm_calls: int = 0
    tokens_estimated: int = 0
    searches: int = 0
    errors: list[str] = []
    used_cache: bool = False


def result_entry(match_id: str, result: NewsRunResult) -> dict:
    """Bentuk JSON yang sama untuk REST dan MCP."""
    data = result.model_dump(mode="json", exclude={"used_cache"})
    return {"match_id": match_id, **data}


def llm_status(settings: Settings | None = None) -> tuple[bool, str]:
    return llm_mod.check_status((settings or get_settings()).news)


class _Run:
    """Keadaan satu panggilan get_match_signals."""

    def __init__(self, force: bool):
        self.force = force
        self.result = NewsRunResult()
        self.llm_down = False
        self.articles: list[Article] | None = None
        self.fpl: dict | None = None
        self.fpl_loaded = False

    def error(self, message: str) -> None:
        if message not in self.result.errors:
            self.result.errors.append(message)


class NewsHarness:
    def __init__(
        self,
        settings: Settings | None = None,
        llm: llm_mod.LlmCall | None = None,
        fetch: Fetch | None = None,
        cache_dir: Path | None = None,
        now: Callable[[], datetime] | None = None,
        search: llm_mod.SearchCall | None = None,
        decide: llm_mod.DecideCall | None = None,
    ):
        self.settings = settings or get_settings()
        self.cfg = self.settings.news
        self.llm = None if self.cfg.provider == "none" else (llm or llm_mod.make_llm(self.cfg))
        self.search = search or llm_mod.make_search(self.cfg)
        self.decide = decide or llm_mod.make_decider(self.settings.sentiment.model)
        self.cache_dir = Path(cache_dir) if cache_dir else self.settings.data_path("news_cache")
        clock = now or (lambda: datetime.now(timezone.utc))
        self.now = lambda: to_utc(clock())
        self.downloader = Downloader(
            fetch or http_fetch(self.cfg.user_agent), self.cache_dir, self.cfg.cache_hours, self.now
        )

    def get_match_signals(self, match: Match, *, force: bool = False) -> NewsRunResult:
        run = _Run(force)
        if not self.cfg.enabled:
            return run.result
        league = self.settings.leagues.get(match.league)
        if league is None:
            run.error(f"liga tidak dikenal di config: {match.league}")
            return run.result
        for team in (match.home_team, match.away_team):
            try:
                self._team(run, match, league, team)
            except Exception as exc:  # kontrak: tidak pernah melempar
                log.exception("news gagal", extra={"match_id": match.match_id, "team": team})
                run.error(f"{team}: {type(exc).__name__}: {exc}")
        return run.result

    def get_sentiment(self, match: Match) -> Sentiment:
        """Nilai berita kedua tim: satu pencarian dan satu pertanyaan. Melempar bila tidak bisa dicek."""
        if self.decide is None:
            raise llm_mod.LlmError(llm_mod.NO_KEY)
        if not self._reserve(1, self.settings.sentiment.max_checks_per_day, "sentiment"):
            raise llm_mod.LlmError(SENTIMENT_LIMIT_ERROR)
        league = self.settings.leagues[match.league]
        search = self.search or llm_mod.perplexity_search
        found = search(sentiment.queries(match, league.news_query), sentiment.MAX_ARTICLES)
        articles = sentiment.pick_articles(found, match, self.now())
        home = away = 0.0
        if articles:
            home, away = self._ask_sentiment(*sentiment.request(match, league.name, articles))
        log.info("sentimen berita", extra={"match_id": match.match_id, "articles": len(articles),
                                           "home": home, "away": away})
        return Sentiment(match_id=match.match_id, home=home, away=away, sources=[a.link for a in articles],
                         as_of=self.now())

    def _ask_sentiment(self, state: dict, questions: dict) -> tuple[float, float]:
        for left in range(self.cfg.max_retries, -1, -1):
            try:
                return sentiment.parse(self.decide(state, questions))
            except ValueError:  # bentuk jawabannya tidak sesuai
                if not left:
                    raise

    # ------------------------------------------------------------ pipeline

    def _team(self, run: _Run, match: Match, league: LeagueCfg, team: str) -> None:
        if league.fpl:
            data = self._fpl(run)
            found = fpl_availability(data, team, self.now()) if data else None
            if found:
                run.result.signals.append(
                    self._signal(match, team, found.absent_players, found.impact,
                                 found.confidence, [FPL_URL], "structured")
                )
                log.info("sinyal terstruktur",
                         extra={"match_id": match.match_id, "team": team, "tokens": 0})
                if not self.cfg.llm_when_structured:
                    return
        if self.llm is None:
            return
        articles = relevant_articles(
            self._articles(run, league) + self._search(run, league, team), team, self.now(),
            sport=match.sport.value, max_articles=self.cfg.max_articles_per_team,
        )
        if self.cfg.fetch_articles:
            articles = [self._with_body(run, item) for item in articles]
        text, links = build_text(articles, self.cfg.max_chars_per_team)
        if text:
            self._ask_llm(run, match, team, text, links)

    def _download(self, run: _Run, url: str) -> str | None:
        try:
            body, cached, warning = self.downloader.get(url, force=run.force)
        except RuntimeError as exc:
            run.error(str(exc))
            return None
        run.result.used_cache |= cached
        if warning:
            run.error(warning)
        return body

    def _fpl(self, run: _Run) -> dict | None:
        if not run.fpl_loaded:
            run.fpl_loaded = True
            body = self._download(run, FPL_URL)
            if body:
                try:
                    data = json.loads(body)
                    if not isinstance(data, dict) or not data.get("teams"):
                        raise ValueError("format tidak dikenal")
                    run.fpl = data
                except ValueError as exc:
                    run.error(f"data FPL tidak valid: {exc}")
        return run.fpl

    def _articles(self, run: _Run, league: LeagueCfg) -> list[Article]:
        if run.articles is None:
            run.articles = []
            for url in league.rss:
                body = self._download(run, url)
                if body is None:
                    continue
                try:
                    run.articles += parse_feed(body)
                except (ValueError, SyntaxError) as exc:  # ParseError turunan SyntaxError
                    run.error(f"feed tidak valid {url}: {exc}")
        return run.articles

    def _search(self, run: _Run, league: LeagueCfg, team: str) -> list[Article]:
        """Cari berita satu tim. Berbayar per permintaan: hasilnya di-cache dan jumlahnya dibatasi per hari."""
        if self.search is None:
            return []
        query = f"{team} {league.news_query}"
        path = self.cache_dir / "search" / f"{hashlib.sha256(query.encode()).hexdigest()}.json"
        found = read_json(path)
        if found and not run.force and self._fresh(found):
            run.result.used_cache = True
        elif not self._reserve(1, self.cfg.max_searches_per_day, "searches"):
            run.error(SEARCH_LIMIT_ERROR)
            return []
        else:
            try:
                found = self.search(query)
            except Exception as exc:
                run.error(f"pencarian berita gagal: {exc}")
                log.warning("pencarian berita gagal", extra={"team": team, "error": str(exc)})
                return []
            run.result.searches += 1
            write_json(path, {**found, "at": self.now().isoformat(), "query": query})
        articles = [replace(a, summary=focus(a.title, a.summary)) for a in parse_results(found)]
        log.info("cari berita", extra={"team": team, "results": len(articles)})
        return articles

    def _with_body(self, run: _Run, item: Article) -> Article:
        if not item.link or not robots_allows(self.downloader, item.link, self.cfg.user_agent):
            return item
        page = self._download(run, item.link)
        extra = keyword_paragraphs(page) if page else ""
        return Article(item.title, extra or item.summary, item.link, item.published)

    # ------------------------------------------------------------ LLM

    def _ask_llm(self, run: _Run, match: Match, team: str, text: str, links: list[str]) -> None:
        ids = {"match_id": match.match_id, "team": team}
        key = hashlib.sha256(
            json.dumps([match.match_id, team, self.cfg.model, text]).encode()
        ).hexdigest()
        path = self.cache_dir / "verdicts" / f"{key}.json"
        verdict = self._cached_verdict(path)
        if verdict is not None:
            run.result.used_cache = True
            if verdict:
                self._add_llm_signal(run, match, team, text, links, verdict)
            return
        if run.llm_down:
            return

        user = (f"Team: {team}\nMatch: {match.home_team} vs {match.away_team}, "
                f"{match.kickoff:%Y-%m-%d}\n<news>\n{text}\n</news>")
        note = ""
        for _ in range(self.cfg.max_retries + 1):
            prompt = user + note
            tokens = len(llm_mod.SYSTEM_PROMPT + prompt) // 4 + self.cfg.max_output_tokens
            if not self._reserve(tokens, self.cfg.daily_token_budget):
                run.error(BUDGET_ERROR)
                log.warning(BUDGET_ERROR, extra={**ids, "tokens": tokens})
                return
            run.result.llm_calls += 1
            run.result.tokens_estimated += tokens
            log.info("panggil LLM", extra={**ids, "tokens": tokens})
            try:
                raw = self.llm(llm_mod.SYSTEM_PROMPT, prompt)
            except Exception as exc:
                run.llm_down = True  # jangan menunggu timeout lagi untuk tim berikutnya
                run.error(f"LLM gagal: {type(exc).__name__}: {exc}")
                log.warning("LLM gagal", extra={**ids, "error": str(exc)})
                return
            try:
                verdict = llm_mod.parse_verdict(raw)
            except (ValueError, TypeError, AttributeError) as exc:
                note = f"\nPrevious reply was invalid ({str(exc)[:120]}). Reply with the JSON object only."
                continue
            write_json(path, {"at": self.now().isoformat(), "verdict": verdict.model_dump()})
            self._add_llm_signal(run, match, team, text, links, verdict)
            return
        # Simpan juga kegagalan (selama cache_hours) agar teks sama tidak membakar token lagi.
        write_json(path, {"at": self.now().isoformat(), "verdict": None})
        run.error(f"{team}: keluaran LLM tidak valid, sinyal diabaikan")
        log.warning("keluaran LLM tidak valid", extra={**ids, "tokens": run.result.tokens_estimated})

    def _cached_verdict(self, path: Path) -> llm_mod.Verdict | bool | None:
        """Verdict tersimpan, False (teks ini sudah gagal), atau None (belum ada)."""
        data = read_json(path)
        if not data:
            return None
        try:
            if data["verdict"] is None:
                return False if self._fresh(data) else None
            return llm_mod.Verdict.model_validate(data["verdict"])
        except (KeyError, ValueError, TypeError):
            return None

    def _fresh(self, saved: dict) -> bool:
        try:
            return self.now() - datetime.fromisoformat(saved["at"]) < timedelta(hours=self.cfg.cache_hours)
        except (KeyError, ValueError, TypeError):
            return False

    def _reserve(self, amount: int, limit: int, name: str = "usage") -> bool:
        """Catat pemakaian harian (hari menurut zona waktu aplikasi) bila masih dalam batas."""
        day = self.now().astimezone(ZoneInfo(self.settings.app.timezone)).date().isoformat()
        path = self.cache_dir / f"{name}.json"
        with _usage_lock:
            usage = read_json(path) or {}
            used = int(usage.get(day, 0))
            if used + amount > limit:
                return False
            usage[day] = used + amount
            write_json(path, dict(sorted(usage.items())[-30:]))
        return True

    # ------------------------------------------------------------ sinyal

    def _add_llm_signal(self, run: _Run, match: Match, team: str, text: str,
                        links: list[str], verdict: llm_mod.Verdict) -> None:
        haystack = fold(text)
        players = list(dict.fromkeys(
            name.strip() for name in verdict.absent_players
            # Harus kata utuh: "Son" tidak boleh cocok dengan "season".
            if fold(name).strip() and re.search(rf"(?<!\w){re.escape(fold(name).strip())}(?!\w)", haystack)
        ))
        run.result.signals.append(
            self._signal(match, team, players, verdict.impact, verdict.confidence, links, "llm")
        )

    def _signal(self, match: Match, team: str, players: list[str], impact: float,
                confidence: float, sources: list[str], origin: str) -> NewsSignal:
        return NewsSignal(
            match_id=match.match_id, team=team, absent_players=players, impact=impact,
            confidence=confidence, sources=sources, as_of=self.now(), origin=origin,
        )
