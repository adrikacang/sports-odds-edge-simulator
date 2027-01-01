"""Endpoint ekspor, workflow n8n, dan docker-compose (tanpa Docker dan tanpa jaringan)."""

from __future__ import annotations

import json
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
import yaml
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from audit_helpers import NOW, cand, make_service
from edge_sim.common.schemas import Match, NewsSignal, Sport
from edge_sim.decision import api as decision_api
from edge_sim.news import api as news_api
from edge_sim.news.harness import NewsRunResult, result_entry
from edge_sim.odds import service as odds_api
from helpers import ROOT

WORKFLOWS = sorted((ROOT / "n8n" / "workflows").glob("*.json"))
APPS = {"odds:8001": odds_api.app, "decision:8002": decision_api.app, "news:8003": news_api.app}


def test_picks_download_and_file(tmp_path, monkeypatch):
    service = make_service(tmp_path, monkeypatch, [NOW])
    client = TestClient(odds_api.create_app(service))

    response = client.get("/picks.xlsx")
    assert response.status_code == 200
    assert response.content[:2] == b"PK"
    assert ".xlsx" in response.headers["content-disposition"]
    assert client.get("/picks.xlsx", headers={"sec-fetch-site": "cross-site"}).status_code == 403

    written = client.post("/picks", json={"days": 2}).json()
    assert list((tmp_path / "data" / "picks").glob("*.xlsx"))
    assert written["file"].endswith(".xlsx") and written["picks"] == 0


def test_picks_requires_json_body(tmp_path, monkeypatch):
    client = TestClient(odds_api.create_app(make_service(tmp_path, monkeypatch, [NOW])))
    assert client.post("/picks", content="days=2").status_code == 415


def test_workflows_exist():
    assert [p.name for p in WORKFLOWS] == ["daily_cron.json", "manual_webhook.json"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.stem)
def test_workflow_connections_and_urls_match_the_apis(path):
    flow = json.loads(path.read_text(encoding="utf-8"))
    names = [n["name"] for n in flow["nodes"]]
    assert len(names) == len(set(names))
    for source, outputs in flow["connections"].items():
        assert source in names
        assert all(link["node"] in names for branch in outputs["main"] for link in branch)
    calls = [n["parameters"] for n in flow["nodes"] if n["type"] == "n8n-nodes-base.httpRequest"]
    assert calls
    for call in calls:
        url = urlsplit(call["url"])
        routes = {(m, r.path) for r in APPS[url.netloc].routes if isinstance(r, APIRoute) for m in r.methods}
        assert (call["method"], url.path) in routes, call["url"]
        assert (call["method"] == "GET") != bool(call.get("sendBody"))


def test_daily_run_missed_while_the_pc_was_off_is_caught_up_once():
    flow = json.loads((ROOT / "n8n" / "workflows" / "daily_cron.json").read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in flow["nodes"]}
    daily = nodes["Jadwal harian 09.00"]
    assert daily["typeVersion"] >= 1.4, "versi lama membuang jadwal yang terlewat"
    assert daily["parameters"]["misfirePolicy"] == "coalesce_owner"
    assert "misfirePolicy" not in nodes["Setiap 30 menit"]["parameters"], "closing odds yang terlewat tidak dikejar"
    # Saat Docker baru menyala, n8n bisa siap lebih dulu daripada layanan yang dipanggilnya.
    assert all(nodes[name]["retryOnFail"] for name in ("Muat data liga", "Cek skor", "Keputusan"))


def test_payloads_between_services_validate():
    """Bentuk JSON yang diteruskan n8n dari satu layanan ke layanan berikutnya."""
    kickoff = NOW + timedelta(days=1)
    match = Match(match_id="EPL:1", league="EPL", sport=Sport.SOCCER, kickoff=kickoff, home_team="A", away_team="B")
    news_api.SignalsRequest.model_validate_json(json.dumps({"matches": [match.model_dump(mode="json")]}))
    signal = NewsSignal(match_id="EPL:1", team="A", impact=-1, confidence=0.5)
    entry = result_entry("EPL:1", NewsRunResult(signals=[signal], llm_calls=1))
    stored = odds_api.StoreNewsRequest.model_validate_json(json.dumps({"results": [entry]}))
    assert stored.results[0].signals == [signal]
    candidate = cand("EPL:1", "A", "B", kickoff)
    decision_api.DecideRequest.model_validate_json(json.dumps({"candidates": [candidate.model_dump(mode="json")]}))


def test_compose_publishes_only_on_localhost():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert {"db", "web", "odds", "decision", "news", "n8n", "ollama"} <= set(services)
    for name, service in services.items():
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", [])), name
    allowed = services["odds"]["environment"]["EDGE_SIM_ALLOWED_HOSTS"].split(",")
    assert {urlsplit(f"//{netloc}").hostname for netloc in APPS} <= set(allowed)


def test_docker_can_read_every_file_it_copies():
    for line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines():
        if line.startswith("COPY"):
            for source in line.split()[1:-1]:
                assert (ROOT / source).exists(), source
