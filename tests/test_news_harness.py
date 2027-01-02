"""News Agent: semua memakai LLM dan fetch tiruan, tanpa jaringan."""

import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
from fastapi.testclient import TestClient

from edge_sim.common.config import LeagueCfg, NewsCfg, SentimentCfg, Settings
from edge_sim.common.schemas import Match, Sport
from edge_sim.news import api, mcp_server
from edge_sim.news.harness import BUDGET_ERROR, SEARCH_LIMIT_ERROR, SENTIMENT_LIMIT_ERROR, NewsHarness, llm_status
from edge_sim.news.llm import LlmError
from edge_sim.news.sources import FPL_URL, fpl_availability, parse_feed, parse_results
from edge_sim.news.trim import build_text, focus, relevant_articles

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
FEED = "https://feed.test/rss"
GOOD = json.dumps({"absent_players": ["Bukayo Saka", "Tokoh Karangan"], "impact": -1.0, "confidence": 0.7})


def rss(*items):
    body = "".join(
        f"<item><title>{title}</title><description><![CDATA[<p>{desc}</p>]]></description>"
        f"<link>https://feed.test/{i}</link><pubDate>{format_datetime(NOW - timedelta(days=age))}</pubDate></item>"
        for i, (title, desc, age) in enumerate(items)
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>{body}</channel></rss>'


NEWS = rss(("Arsenal injury blow", "Bukayo Saka ruled out for Arsenal", 1))


class Fetch:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url):
        self.calls.append(url)
        if url not in self.pages:
            raise OSError("offline")
        return self.pages[url]


class Llm:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, system, user):
        self.prompts.append(user)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def settings(tmp_path, fpl=False, **news):
    return Settings(
        root=tmp_path,
        news=NewsCfg(**news),
        leagues={"EPL": LeagueCfg(name="EPL", sport=Sport.SOCCER, fpl=fpl, rss=[FEED])},
    )


def harness(tmp_path, llm, pages=None, **kwargs):
    fetch = Fetch({FEED: NEWS} if pages is None else pages)
    return NewsHarness(settings(tmp_path, **kwargs), llm=llm, fetch=fetch,
                       cache_dir=tmp_path / "cache", now=lambda: NOW)


def match(home="Arsenal", away="Chelsea"):
    return Match(match_id="m1", league="EPL", sport=Sport.SOCCER, kickoff=NOW + timedelta(days=1),
                 home_team=home, away_team=away)


def test_filter_keeps_relevant_and_caps_chars():
    items = parse_feed(rss(
        ("Man City injury latest", "Rodri is a doubt", 1),
        ("Man City injury latest!", "Rodri is a doubt", 2),  # judul hampir sama
        ("City council injury figures", "Road injuries rise in the United Kingdom", 1),
        ("Manchester City unveil new kit", "Shirt goes on sale", 1),
        ("Manchester City injury", "Old story", 30),
        ("Manchester City: Haaland absen", "cedera " + "x" * 900, 3),
    ))
    found = relevant_articles(items, "Manchester City", NOW)
    assert [a.title for a in found] == ["Man City injury latest", "Manchester City: Haaland absen"]
    text, links = build_text(found, 200)
    assert len(text) <= 200 and len(links) == 2
    assert "<p>" not in text


@pytest.mark.parametrize("team,title", [
    ("Atlético Madrid", "Atletico injury news before the derby"),   # media Inggris menulis tanpa aksen
    ("Málaga", "Malaga striker ruled out"),
    ("Queens Park Rangers", "QPR defender suspended"),
    ("Paris Saint-Germain", "Paris St-Germain winger ruled out"),
    ("Bodø/Glimt", "Bodo/Glimt striker suspended"),
])
def test_filter_knows_short_names_of_new_leagues(team, title):
    items = parse_feed(rss((title, "Detail", 0), ("Villarreal injury list", "Detail", 0)))
    assert [a.title for a in relevant_articles(items, team, NOW)] == [title]


def test_inter_milan_news_is_not_mixed_with_inter_miami():
    items = parse_feed(rss(("Inter Miami injury latest", "Detail", 0), ("Inter Milan injury latest", "Detail", 0)))
    assert [a.title for a in relevant_articles(items, "Inter Milan", NOW)] == ["Inter Milan injury latest"]


def fpl_data():
    def player(name, team, status, points, chance=None, days=1):
        return {"web_name": name, "team": team, "status": status, "total_points": points,
                "chance_of_playing_next_round": chance, "minutes": 900,
                "news": "", "news_added": (NOW - timedelta(days=days)).isoformat()}

    return {
        "teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Man Utd"}],
        "elements": [
            player("Saka", 1, "i", 8),
            player("Rice", 1, "d", 10, days=40),
            player("Loan", 1, "u", 2),
            player("Fit", 1, "a", 80),
            player("Bruno", 2, "a", 100),
        ],
    }


def test_structured_impact():
    found = fpl_availability(fpl_data(), "Arsenal FC", NOW)
    # 1.0*1.0*0.08 + 0.5*0.3*0.10 = 0.095 -> -0.095/0.08
    assert found.impact == -1.19
    assert found.absent_players == ["Saka", "Rice"]
    assert fpl_availability(fpl_data(), "Manchester United", NOW).impact == 0
    assert fpl_availability(fpl_data(), "Persib", NOW) is None


def test_structured_skips_llm(tmp_path):
    llm = Llm(GOOD)
    h = harness(tmp_path, llm, {FPL_URL: json.dumps(fpl_data())}, fpl=True)
    result = h.get_match_signals(match("Arsenal", "Manchester United"))
    assert [s.origin for s in result.signals] == ["structured", "structured"]
    assert result.signals[0].sources == [FPL_URL] and result.signals[0].as_of == NOW
    assert not llm.prompts and not result.errors
    assert h.downloader.fetch.calls == [FPL_URL]


def test_invalid_output_retried_twice_then_ignored(tmp_path):
    llm = Llm("bukan json")
    result = harness(tmp_path, llm).get_match_signals(match())
    assert len(llm.prompts) == result.llm_calls == 3
    assert not result.signals and result.errors
    assert harness(tmp_path, llm).get_match_signals(match()).llm_calls == 0


def test_valid_after_one_retry(tmp_path):
    llm = Llm('{"impact": 9}', GOOD)
    result = harness(tmp_path, llm).get_match_signals(match())
    assert result.llm_calls == 2 and result.tokens_estimated > 440
    (signal,) = result.signals
    assert signal.team == "Arsenal" and signal.origin == "llm"
    assert signal.absent_players == ["Bukayo Saka"]  # nama karangan dibuang
    assert signal.sources == ["https://feed.test/0"]


def test_cache_prevents_second_call(tmp_path):
    llm = Llm(GOOD)
    h = harness(tmp_path, llm)
    h.get_match_signals(match())
    second = h.get_match_signals(match())
    assert second.llm_calls == 0 and second.used_cache and len(second.signals) == 1
    forced = h.get_match_signals(match(), force=True)
    assert forced.llm_calls == 0 and len(llm.prompts) == 1
    assert h.downloader.fetch.calls == [FEED, FEED]


def test_budget_blocks_llm(tmp_path):
    llm = Llm(GOOD)
    result = harness(tmp_path, llm, daily_token_budget=100).get_match_signals(match())
    assert not llm.prompts and result.errors == [BUDGET_ERROR]


def found(**item):
    return {"results": [{"title": "Arsenal injury list", "url": "https://cedera.test/arsenal",
                         "snippet": "Bukayo Saka is ruled out", "date": "2026-12-31", **item}]}


class Search:
    def __init__(self, reply):
        self.reply, self.queries = reply, []

    def __call__(self, query, max_results=5):
        self.queries.append(query)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def searching(tmp_path, llm, search, **news):
    """RSS kosong, jadi satu-satunya sumber berita adalah pencarian."""
    return NewsHarness(settings(tmp_path, **news), llm=llm, fetch=Fetch({FEED: rss()}), search=search,
                       cache_dir=tmp_path / "cache", now=lambda: NOW)


def test_search_feeds_the_llm_once_per_team_and_is_cached(tmp_path):
    llm, search = Llm(GOOD), Search(found())
    news = searching(tmp_path, llm, search)
    first = news.get_match_signals(match())
    assert search.queries == ["Arsenal injury team news", "Chelsea injury team news"]
    assert first.searches == 2 and first.llm_calls == 1  # hasilnya tidak menyebut Chelsea
    (signal,) = first.signals
    assert signal.absent_players == ["Bukayo Saka"] and signal.sources == ["https://cedera.test/arsenal"]
    again = news.get_match_signals(match())
    assert len(search.queries) == 2 and again.searches == 0 and again.signals


def test_search_stops_at_the_daily_limit(tmp_path):
    search = Search(found())
    result = searching(tmp_path, Llm(GOOD), search, max_searches_per_day=1).get_match_signals(match())
    assert len(search.queries) == 1 and result.signals
    assert result.errors == [SEARCH_LIMIT_ERROR]


def test_failed_search_is_reported_and_the_match_continues(tmp_path):
    result = searching(tmp_path, Llm(GOOD), Search(OSError("putus"))).get_match_signals(match())
    assert result.errors == ["pencarian berita gagal: putus"] and not result.signals


def asking(tmp_path, *scores, reply=None, **limits):
    """News Agent dengan jawaban sentimen tetap (skala API 0 sampai 4); pertanyaannya dicatat di `asked`."""
    answers = [{"answers": {"home": {"score": h}, "away": {"score": a}}} for h, a in scores]
    cfg = settings(tmp_path)
    cfg.sentiment = SentimentCfg(**limits)
    news = NewsHarness(cfg, llm=Llm(GOOD), fetch=Fetch({}), search=Search(found() if reply is None else reply),
                       cache_dir=tmp_path / "cache", now=lambda: NOW,
                       decide=lambda *question: news.asked.append(question) or answers.pop(0))
    news.asked = []
    return news


def test_sentiment_costs_one_search_and_one_question_about_the_news_only(tmp_path):
    news = asking(tmp_path, (1, 2.5))
    mood = news.get_sentiment(match())
    assert (mood.home, mood.away) == (-1, 0.5) and mood.sources == ["https://cedera.test/arsenal"]
    assert news.search.queries == [["Arsenal vs Chelsea preview", "Arsenal injury team news", "Chelsea injury team news"]]
    (state, questions), = news.asked
    assert set(state) == {"match", "news"} and set(questions) == {"home", "away"}, "odds dan peluang tidak dikirim"


def test_sentiment_without_news_is_neutral_and_skips_the_model(tmp_path):
    news = asking(tmp_path, reply={"results": []})
    mood = news.get_sentiment(match())
    assert (mood.home, mood.away, mood.sources, news.asked) == (0, 0, [], [])


def test_invalid_sentiment_is_asked_again_at_most_twice(tmp_path):
    news = asking(tmp_path, (9, 1), (3, 1), (9, 1), (9, 1), (9, 1))
    assert news.get_sentiment(match()).home == 1 and len(news.asked) == 2
    with pytest.raises(ValueError):
        news.get_sentiment(match())
    assert len(news.asked) == 5


def test_sentiment_has_its_own_daily_limit_and_needs_a_key(tmp_path):
    news = asking(tmp_path, (2, 2), max_checks_per_day=1)
    news.get_sentiment(match())
    with pytest.raises(LlmError, match=SENTIMENT_LIMIT_ERROR):
        news.get_sentiment(match())
    assert len(news.search.queries) == 1
    with pytest.raises(LlmError, match="PERPLEXITY_API_KEY belum diisi"):
        harness(tmp_path, Llm(GOOD)).get_sentiment(match())


def test_snippet_keeps_the_news_and_drops_titles_bylines_and_menus():
    snippet = """Saka Injury: Out a month | RotoWire
# Saka Injury: Out a month
Written by RotoWire Staff
- Team News
...
Arsenal host Chelsea on Saturday.
Saka is sidelined with a hamstring problem."""
    assert focus("Saka Injury: Out a month", snippet) == (
        "Saka is sidelined with a hamstring problem. Arsenal host Chelsea on Saturday.")


def test_search_results_need_a_date_to_prove_they_are_fresh():
    undated, updated = found(date=None), found(date=None, last_updated="2026-12-30")
    assert parse_results(undated) == [] and parse_results({}) == []
    assert parse_results(updated)[0].published == datetime(2026, 12, 30, tzinfo=timezone.utc)


def test_provider_none_never_calls(tmp_path):
    llm = Llm(GOOD)
    result = harness(tmp_path, llm, provider="none").get_match_signals(match())
    assert not llm.prompts and not result.signals and not result.errors
    assert llm_status(settings(tmp_path, provider="none"))[0] is False


def test_failures_are_reported_not_raised(tmp_path):
    offline = harness(tmp_path, Llm(GOOD), {}).get_match_signals(match())
    assert offline.errors and not offline.signals

    def broken(system, user):
        raise TimeoutError("lambat")

    result = harness(tmp_path, broken).get_match_signals(match())
    assert result.llm_calls == 1 and "LLM gagal" in result.errors[0]


@pytest.fixture
def mocked(tmp_path):
    return harness(tmp_path, Llm(GOOD))


def test_api(mocked, monkeypatch):
    monkeypatch.setattr(api, "llm_status", lambda s: (True, "tiruan"))
    api.app.dependency_overrides[api.get_harness] = lambda: mocked
    try:
        client = TestClient(api.app)
        assert client.get("/health").json() == {"status": "ok", "llm": {"available": True, "detail": "tiruan"}}
        body = client.post("/signals", json={"matches": [match().model_dump(mode="json")]}).json()
    finally:
        api.app.dependency_overrides.clear()
    (entry,) = body["results"]
    assert entry["match_id"] == "m1" and entry["llm_calls"] == 1
    assert entry["signals"][0]["team"] == "Arsenal"


def test_mcp_tool(mocked, monkeypatch):
    monkeypatch.setattr(mcp_server, "_harness", lambda: mocked)
    out = mcp_server.get_news_signal("m1", "EPL", "Arsenal", "Chelsea", "2027-01-02T12:00:00Z")
    assert out["signals"][0]["impact"] == -1.0 and out["errors"] == []
    assert mcp_server.get_news_signal("m1", "XXX", "A", "B", "2027-01-02")["errors"]
