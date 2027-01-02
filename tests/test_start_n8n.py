"""Peluncur n8n (scripts/start_n8n.py) tanpa Docker: panggilan ke kontainer diganti tiruan."""

from __future__ import annotations

import json
import re
import subprocess
from urllib.parse import urlsplit

import pytest
import yaml

import start_n8n
from helpers import ROOT

DAILY, MANUAL = "edgeSimDaily0001", "edgeSimManual001"
FLOWS = {flow["id"]: flow for flow in (json.loads(p.read_text(encoding="utf-8")) for p in start_n8n.WORKFLOWS.glob("*.json"))}


class FakeN8n:
    """Meniru CLI n8n di kontainer: daftar, ekspor, impor (selalu nonaktif), dan publish."""

    def __init__(self, present=(), active=(), broken=None, old=()):
        self.present, self.active, self.broken, self.calls = set(present), set(active), broken, []
        self.old = set(old)  # terpasang dengan satu node lebih sedikit

    def __call__(self, *args, **options):
        command, rest = args[5], args[6:]  # compose exec -T n8n n8n <perintah> ...
        self.calls.append(command)
        if command == self.broken:
            return subprocess.CompletedProcess(args, 1, "", "galat tiruan")
        if command == "import:workflow":
            self.present.add({"daily_cron.json": DAILY, "manual_webhook.json": MANUAL}[rest[0].rsplit("/", 1)[1]])
        if command == "publish:workflow":
            self.active.add(rest[0].removeprefix("--id="))
        if command == "export:workflow":
            flow = FLOWS[rest[0].removeprefix("--id=")]
            moved = [{**node, "position": [0, 0]} for node in flow["nodes"]]
            shown = {**flow, "nodes": moved[:-1] if flow["id"] in self.old else moved, "versionId": "x"}
            return subprocess.CompletedProcess(args, 0, json.dumps([shown]), "")
        listed = self.active if "--active=true" in rest else self.present
        return subprocess.CompletedProcess(args, 0, "\n".join(listed) if command == "list:workflow" else "", "")


def test_new_workflows_are_imported_then_published(monkeypatch):
    fake = FakeN8n()
    monkeypatch.setattr(start_n8n, "docker", fake)
    start_n8n.install_workflows()
    assert fake.active == {DAILY, MANUAL}


def test_existing_workflows_are_left_alone(monkeypatch, capsys):
    """Menggeser node di kanvas bukan perbedaan."""
    fake = FakeN8n(present={DAILY, MANUAL}, active={DAILY})
    monkeypatch.setattr(start_n8n, "docker", fake)
    monkeypatch.setattr(start_n8n, "agrees_to_update", lambda name: pytest.fail("tidak perlu bertanya"))
    start_n8n.install_workflows()
    assert set(fake.calls) == {"list:workflow", "export:workflow"}
    lines = capsys.readouterr().out.splitlines()
    assert "sudah aktif" in lines[0] and "tidak aktif" in lines[1]  # yang nonaktif dilaporkan, bukan disembunyikan


@pytest.mark.parametrize("answer", ["y", "", None])
def test_older_workflow_is_replaced_only_with_permission(monkeypatch, capsys, answer):
    """None: dijalankan tanpa layar, jadi tidak ada yang bisa ditanya."""
    fake = FakeN8n(present={DAILY, MANUAL}, active={DAILY, MANUAL}, old={DAILY})
    monkeypatch.setattr(start_n8n, "docker", fake)
    monkeypatch.setattr(start_n8n.sys.stdin, "isatty", lambda: answer is not None, raising=False)
    monkeypatch.setattr("builtins.input", lambda question: answer)
    start_n8n.install_workflows()
    assert fake.calls.count("import:workflow") == fake.calls.count("publish:workflow") == (answer == "y")
    assert ("berbeda dari versi terbaru" in capsys.readouterr().out) == (answer != "y")


@pytest.mark.parametrize("command", ["list:workflow", "import:workflow", "publish:workflow"])
def test_a_failing_n8n_command_stops_with_its_message(monkeypatch, command):
    monkeypatch.setattr(start_n8n, "docker", FakeN8n(broken=command))
    with pytest.raises(SystemExit, match="galat tiruan"):
        start_n8n.install_workflows()


@pytest.mark.parametrize("text", ["A=1\nPOSTGRES_PASSWORD=\nB=2\n", "A=1\nB=2\n"])
def test_empty_password_is_filled_once(tmp_path, text):
    env = tmp_path / ".env"
    env.write_text(text, encoding="utf-8")
    assert start_n8n.ensure_password(env)
    filled = env.read_text(encoding="utf-8")
    assert re.search(r"(?m)^POSTGRES_PASSWORD=[A-Za-z0-9]{28}$", filled)
    assert {"A=1", "B=2"} < set(filled.splitlines())
    assert not start_n8n.ensure_password(env)
    assert env.read_text(encoding="utf-8") == filled


def test_slow_news_health_check_is_not_reported_as_down(monkeypatch):
    """Tanpa Ollama, /health berita baru menjawab setelah sekitar 4 detik."""
    class Reply:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def slow(url, timeout):
        if timeout < 5:
            raise TimeoutError
        return Reply()

    monkeypatch.setattr(start_n8n, "urlopen", slow)
    start_n8n.wait_until_healthy(limit=1)


def test_health_checks_match_compose_ports():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    for name, url in start_n8n.HEALTH.items():
        assert services[name]["ports"][0].startswith(f"127.0.0.1:{urlsplit(url).port}:")
