"""Penyimpan kunci API (scripts/set_key.py) tanpa jendela dan tanpa jaringan."""

from __future__ import annotations

import io
from urllib.error import HTTPError

import pytest

import set_key

KEY = "a1b2" * 8
BEFORE = "# kunci\nODDS_API_KEY=\nTIMEZONE=Asia/Jakarta\n"


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text(BEFORE, encoding="utf-8")
    monkeypatch.setattr(set_key, "ENV", path)
    monkeypatch.setattr(set_key.sys, "argv", ["set_key.py"])
    monkeypatch.setattr(set_key, "ask", lambda name: (name, f" {KEY}\n"))
    monkeypatch.setattr(set_key, "check_odds_api", lambda key: "Kuncinya berfungsi.")
    return path


def test_key_replaces_only_its_own_line_and_is_never_printed(env, capsys):
    set_key.main()
    assert env.read_text(encoding="utf-8") == BEFORE.replace("ODDS_API_KEY=", f"ODDS_API_KEY={KEY}")
    assert KEY not in capsys.readouterr().out


@pytest.mark.parametrize("typed", ["", "abc", "kunci dengan spasi yang cukup panjang"])
def test_empty_or_broken_input_saves_nothing(env, monkeypatch, typed):
    monkeypatch.setattr(set_key, "ask", lambda name: (name, typed))
    with pytest.raises(SystemExit):
        set_key.main()
    assert env.read_text(encoding="utf-8") == BEFORE


def test_the_window_offers_the_first_missing_key(env):
    assert set_key.first_empty(env) == "ODDS_API_KEY"
    set_key.main()
    assert set_key.first_empty(env) == "BALLDONTLIE_API_KEY"


def test_key_rejected_by_the_odds_api_stops_before_saving(monkeypatch):
    def reject(request, timeout):
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO())

    monkeypatch.setattr(set_key, "urlopen", reject)
    with pytest.raises(SystemExit, match="tidak disimpan"):
        set_key.check_odds_api(KEY)
