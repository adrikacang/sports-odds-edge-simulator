"""Halaman Analytics: semua angka dihitung dari ledger, termasuk akun yang sudah diarsipkan."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from audit_helpers import NOW, make_service
from edge_sim.common.schemas import Decision, OddsQuote, Sport
from edge_sim.data_sources.http import SourceError
from edge_sim.web.app import create_app
from helpers import ROOT

# (hari, liga, pilihan, odds, stake, asal, hasil kandang-tandang, closing)
BETS = [
    (0, "EPL", "home", 2.0, 100_000, "ok", (2, 0), 1.9),       # menang +100.000
    (0, "EPL", "draw", 3.5, 50_000, "ok", (1, 0), 3.6),        # kalah   -50.000
    (1, "LALIGA", "away", 5.0, 40_000, "manual", (0, 0), None),  # kalah   -40.000
    (2, "LALIGA", "home", 1.8, 60_000, "ok", None, None),      # menunggu
]


@pytest.fixture
def service(tmp_path, monkeypatch):
    clock = [NOW]
    service = make_service(tmp_path, monkeypatch, clock)
    account = service.account_row().id
    for i, (day, league, selection, odds, stake, code, score, closing) in enumerate(BETS):
        kickoff = NOW + timedelta(days=day, hours=6 + i)
        decision = Decision(match_id=f"{league}:{i}", market="1X2", selection=selection, odds=odds, p_model=0.5,
                            edge=0.1, stake=stake, action="bet", reason_code=code, alasan="uji", league=league,
                            home_team=f"A{i}", away_team=f"B{i}", kickoff=kickoff)
        service.ledger.add_rows([service.ledger.decision_row(account, decision, Sport.SOCCER, NOW)])
        match = service._bet_match(service.ledger.decisions(account)[-1])
        if closing:
            prices = {"home": 3.0, "draw": 3.0, "away": 3.0, selection: closing}
            service.ledger.set_closing(OddsQuote(match_id=match.match_id, kind="closing", captured_at=NOW, **prices), "proportional")
        if score:
            service.ledger.settle_match(match.model_copy(update=dict(zip(("home_score", "away_score"), score))), kickoff)
    clock[0] = NOW + timedelta(days=1, hours=20)
    return service


def test_numbers_match_the_ledger(service):
    account, = service.analytics()["accounts"]
    summary = account["summary"]
    assert account["active"] and account["bankroll"] == service.account()["bankroll"] == 10_010_000
    assert (summary["n_bets"], summary["settled"], summary["wins"], summary["losses"], summary["pending"]) == (4, 3, 1, 2, 1)
    assert summary["profit"] == 10_000 and summary["roi"] == pytest.approx(10_000 / 190_000)
    assert summary["expected_wins"] == 1.5 and summary["hit_rate"] == pytest.approx(1 / 3)
    assert summary["clv_count"] == 2 and summary["clv_beat_rate"] == 0.5
    assert summary["clv_mean"] == pytest.approx((2.0 / 1.9 - 1 + 3.5 / 3.6 - 1) / 2)
    assert summary["roi_ci_low"] < summary["roi"] < summary["roi_ci_high"]
    assert summary["max_drawdown"] == pytest.approx(90_000 / 10_100_000)
    assert account["verdict"]["title"] == "Sampel terlalu kecil untuk disimpulkan"


def test_curve_and_days_end_at_the_bankroll(service):
    account, = service.analytics()["accounts"]
    assert [p["bankroll"] for p in account["equity"]] == [10_000_000, 10_100_000, 10_050_000, 10_010_000]
    assert account["equity"] == service.account()["equity"], "Ringkasan dan Analytics memakai kurva yang sama"
    days = account["daily"]
    assert [(d["date"], d["settled"], d["profit"], d["bankroll"]) for d in days] == [
        ("2026-09-02", 1, -40_000, 10_010_000), ("2026-09-01", 2, 50_000, 10_050_000)]


def test_every_grouping_adds_up_to_the_total(service):
    account, = service.analytics()["accounts"]
    for name, rows in account["groups"].items():
        for key in ("n_bets", "settled", "wins", "profit"):
            assert sum(row[key] for row in rows) == account["summary"][key], (name, key)
    groups = {name: [row["key"] for row in rows] for name, rows in account["groups"].items()}
    assert groups == {"source": ["model", "manual"], "league": ["EPL", "LALIGA"],
                      "selection": ["home", "draw", "away"],
                      "odds": ["di bawah 2,00", "2,00 - 2,99", "3,00 - 4,99", "5,00 ke atas"]}


def test_history_lists_every_bet_and_keeps_archived_accounts(service):
    service.reset_account(5_000_000)
    service.reset_account(1_000_000)
    client = TestClient(create_app(service))
    new, old = client.get("/api/analytics").json()["accounts"]
    assert new["active"] and new["initial_bankroll"] == 1_000_000 and new["bets"] == []
    assert new["verdict"] is None and new["equity"] == [] and new["summary"]["roi"] is None
    assert not old["active"] and len(old["bets"]) == 4, "akun kosong yang langsung diganti tidak ikut ditampilkan"
    assert [b["match_id"] for b in old["bets"]] == ["LALIGA:3", "LALIGA:2", "EPL:1", "EPL:0"]


def test_countdown_matches_the_n8n_schedule(service):
    """Hitung mundur di dashboard memakai config.yaml, jadwal sebenarnya ada di workflow n8n."""
    flow = json.loads((ROOT / "n8n" / "workflows" / "daily_cron.json").read_text(encoding="utf-8"))
    node = next(n for n in flow["nodes"] if n["name"] == "Jadwal harian 09.00")
    minute, hour, *rest = node["parameters"]["rule"]["interval"][0]["expression"].split()
    assert rest == ["*", "*", "*"] and flow["settings"]["timezone"] == service.settings.app.timezone
    assert service.settings.app.daily_run == f"{int(hour):02d}:{int(minute):02d}"


def test_next_run_and_n8n_state(tmp_path, monkeypatch):
    clock = [NOW]  # 12.00 WIB
    service = make_service(tmp_path, monkeypatch, clock)
    asked = []
    service.fetch = lambda url, **kwargs: asked.append(url)
    assert service.status()["automation"] == {"daily_run": "09:00", "next_run": "2026-09-02T02:00:00Z", "online": True}
    monkeypatch.setenv("N8N_URL", "http://n8n:5678")
    clock[0] = NOW - timedelta(hours=4)  # 08.00 WIB
    assert service.status()["automation"]["next_run"] == "2026-09-01T02:00:00Z"
    assert asked == ["http://127.0.0.1:5678/healthz", "http://n8n:5678/healthz"]

    def down(url, **kwargs):
        raise SourceError("ConnectError")

    service.fetch = down
    assert service.status()["automation"]["online"] is False
