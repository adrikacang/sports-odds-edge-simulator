"""Penjalan mini workflow n8n: mengikuti koneksi di JSON dan memanggil layanan asli di dalam proses.

Hanya mendukung bentuk node yang dipakai proyek ini, dan gagal keras bila bertemu bentuk lain.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

TRIGGERS = {"scheduleTrigger", "manualTrigger", "webhook"}


def _body(expression: str, item: dict, outputs: dict[str, dict]) -> dict:
    """Nilai dari `={}` atau `={{ JSON.stringify({ kunci: $json.x || [], lain: 2 }) }}`.

    Cadangannya boleh berupa JSON atau keluaran node lain: `$('Nama').first().json.x`.
    """
    inner = re.fullmatch(r"=\{\{ JSON\.stringify\(\{ (.*) \}\) \}\}", expression)
    if inner is None:
        return json.loads(expression.removeprefix("="))
    body = {}
    for part in inner[1].split(", "):
        key, value = part.split(": ")
        if value.startswith("$json."):
            name, _, fallback = value.removeprefix("$json.").partition(" || ")
            found = item.get(name)
            if found is None and fallback:
                other = re.fullmatch(r"\$\('(.+)'\)\.first\(\)\.json\.(\w+)", fallback)
                found = outputs[other[1]][other[2]] if other else json.loads(fallback)
            body[key] = found
        else:
            body[key] = json.loads(value)
    return body


def run_workflow(path: Path, trigger: str, clients: dict) -> tuple[list[str], dict]:
    """Jalankan dari `trigger` sampai selesai. Return (urutan node yang dilewati, keluaran terakhir)."""
    flow = json.loads(path.read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in flow["nodes"]}
    trail, item, name, outputs = [], {}, trigger, {}
    while True:
        node, branch = nodes[name], 0
        kind, params = node["type"].rsplit(".", 1)[-1], node["parameters"]
        trail.append(name)
        if kind == "httpRequest":
            url = urlsplit(params["url"])
            kwargs = {"json": _body(params["jsonBody"], item, outputs)} if params.get("sendBody") else {}
            reply = clients[url.netloc].request(params["method"], f"{url.path}?{url.query}", **kwargs)
            if reply.status_code >= 400:
                assert node.get("onError") == "continueRegularOutput", f"{name}: {reply.status_code} {reply.text}"
                item = {"error": reply.text}
            elif "response" in params.get("options", {}):
                item = {"file": reply.content}
            else:
                item = reply.json()
        elif kind == "if":
            test, = params["conditions"]["conditions"]
            assert test["leftValue"] == "={{ $json.matches.length }}" and test["operator"]["operation"] == "gt"
            branch = 0 if len(item["matches"]) > test["rightValue"] else 1
        else:
            assert kind in TRIGGERS | {"respondToWebhook", "wait"}, f"node belum didukung: {kind}"
        outputs[name] = item
        links = flow["connections"].get(name, {"main": [[]]})["main"][branch]
        if not links:
            return trail, item
        name = links[0]["node"]
