"""Adapter Apify: odds Amerika dikonversi dan angka yang salah format ditolak (tanpa jaringan)."""

from __future__ import annotations

import json

import pytest

from edge_sim.common.config import ApifyActorCfg
from edge_sim.common.schemas import Sport
from edge_sim.data_sources.http import Reply, SourceError
from edge_sim.data_sources.odds_providers import ApifyOdds

FIELDS = {"home_team": "home", "away_team": "away", "kickoff": "time",
          "home_odds": "odds.0.home", "draw_odds": "odds.0.draw", "away_odds": "odds.0.away"}


def read(sport, *games, odds_format="american"):
    """Jalankan adapter; tiap laga = (home, away) atau (home, draw, away) seperti dikirim actor."""
    items = [{"home": "Real Madrid", "away": "Elche", "time": "2027-01-02T20:00:00Z",
              "odds": [dict(zip(sport.selections, game))]} for game in games]
    actor = ApifyActorCfg(actor="pengguna/actor", fields=FIELDS, odds_format=odds_format)
    events = ApifyOdds("token", actor, lambda url, **options: Reply(json.dumps(items))).odds("", sport)
    return [tuple(event.prices[k] for k in sport.selections) for event in events]


@pytest.mark.parametrize("sent, expected", [
    (("-175", "+145"), (1 + 100 / 175, 2.45)),
    (("EVEN", -120), (2.0, 1 + 100 / 120)),
])
def test_american_odds_become_decimal(sent, expected):
    assert read(Sport.BASKETBALL, sent) == [pytest.approx(expected)]


def test_decimal_is_still_the_default_format():
    assert ApifyActorCfg(actor="pengguna/actor").odds_format == "decimal"
    assert read(Sport.SOCCER, ("1.55", "4.2", "6.0"), odds_format="decimal") == [(1.55, 4.2, 6.0)]


def test_american_odds_read_as_decimal_are_refused():
    # Tanpa pemeriksaan, +150 menjadi odds desimal 150 dan memunculkan edge palsu yang sangat besar.
    with pytest.raises(SourceError, match="odds_format"):
        read(Sport.SOCCER, ("+150", "+230", "+180"), odds_format="decimal")


def test_one_bad_game_does_not_drop_the_others():
    assert len(read(Sport.BASKETBALL, ("-175", "+145"), ("-50", "+145"), ("+900", "+900"))) == 1
