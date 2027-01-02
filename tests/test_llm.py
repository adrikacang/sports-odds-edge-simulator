"""Klien LLM: bentuk permintaan, pesan galat, dan cek status, tanpa jaringan."""

from __future__ import annotations

import httpx
import pytest

from edge_sim.common.config import NewsCfg
from edge_sim.news import llm

KEY = "pplx-" + "x" * 32
CFG = NewsCfg(provider="perplexity", model="perplexity/uji")
ANSWER = '{"absent_players": ["Saka"], "impact": -1, "confidence": 0.8}'


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("PERPLEXITY_API_KEY", KEY)
    monkeypatch.setattr(llm, "_status", {})


def reply(monkeypatch, method, status, body):
    """Ganti httpx.<method> dengan jawaban tetap; kembalikan catatan panggilannya."""
    calls = []

    def fake(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return httpx.Response(status, json=body, request=httpx.Request(method.upper(), url))

    monkeypatch.setattr(llm.httpx, method, fake)
    return calls


def test_perplexity_request_has_no_reasoning_and_a_hard_output_limit(monkeypatch):
    calls = reply(monkeypatch, "post", 200, {"choices": [{"message": {"content": ANSWER}}]})
    verdict = llm.parse_verdict(llm.make_llm(CFG)("sistem", "berita"))
    assert verdict.absent_players == ["Saka"]
    (call,) = calls
    assert call["url"] == "https://api.perplexity.ai/orchestrator/v1/chat/completions"
    assert call["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert call["json"]["reasoning_effort"] == "none"
    assert call["json"]["max_tokens"] == CFG.max_output_tokens
    assert call["json"]["response_format"]["type"] == "json_schema"


@pytest.mark.parametrize("busy, calls_made", [(1, 2), (9, 4)])
def test_rate_limit_waits_as_told_then_gives_up(monkeypatch, busy, calls_made):
    waits, answers = [], [httpx.Response(429, headers={"retry-after": "2"}, json={"error": {"message": "pelan"}})] * busy
    answers.append(httpx.Response(200, json={"results": []}))
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kwargs: answers.pop(0))
    if busy < 4:
        assert llm.make_search(CFG)("Real Betis") == {"results": []}
    else:
        with pytest.raises(llm.LlmError, match="429 pelan"):
            llm.make_search(CFG)("Real Betis")
    assert waits == [2.0] * (calls_made - 1)


def test_search_asks_for_this_weeks_news_in_the_cheapest_mode(monkeypatch):
    calls = reply(monkeypatch, "post", 200, {"results": []})
    assert llm.make_search(CFG)("Real Betis injury team news") == {"results": []}
    (call,) = calls
    assert call["url"] == "https://api.perplexity.ai/search"
    assert call["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert call["json"]["search_type"] == "fast" and call["json"]["search_recency_filter"] == "week"


def test_search_is_only_for_perplexity_and_can_be_switched_off():
    assert llm.make_search(NewsCfg()) is None
    assert llm.make_search(CFG.model_copy(update={"max_searches_per_day": 0})) is None


def test_sentiment_question_goes_to_the_decision_model(monkeypatch):
    answers = {"answers": {"home": {"score": 1}}, "usage": {"input_tokens": 9}}
    calls = reply(monkeypatch, "post", 200, answers)
    assert llm.make_decider("model-uji")({"news": []}, {"home": {}}) == answers
    (call,) = calls
    assert call["url"] == "https://api.perplexity.ai/v1/decisions"
    assert call["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert call["json"] == {"model": "model-uji", "state": {"news": []}, "questions": {"home": {}}}
    monkeypatch.setenv("PERPLEXITY_API_KEY", "")
    assert llm.make_decider("model-uji") is None


@pytest.mark.parametrize("status, error, message", [
    (401, {"type": "insufficient_quota"}, "kredit API habis"),
    (401, {"type": "invalid_api_key", "message": f"bad key {KEY}"}, "kunci API ditolak"),
    (402, {"message": "requires usage tier 2"}, "requires usage tier 2"),
    (502, None, "HTTP 502"),
])
def test_errors_say_what_to_fix_and_never_show_the_key(monkeypatch, status, error, message):
    reply(monkeypatch, "post", status, {"error": error})
    with pytest.raises(llm.LlmError, match=message) as caught:
        llm.make_llm(CFG)("sistem", "berita")
    assert KEY not in str(caught.value)


def test_status_is_reused_instead_of_asking_every_time(monkeypatch):
    calls = reply(monkeypatch, "get", 200, {"id": CFG.model})
    assert llm.check_status(CFG)[0] and llm.check_status(CFG)[0]
    assert [c["url"] for c in calls] == ["https://api.perplexity.ai/orchestrator/v1/models/perplexity/uji"]


def test_status_without_a_key_points_to_the_key_window(monkeypatch):
    monkeypatch.delenv("PERPLEXITY_API_KEY")
    assert llm.check_status(CFG) == (False, "PERPLEXITY_API_KEY belum diisi. Buka isi_kunci.bat")
