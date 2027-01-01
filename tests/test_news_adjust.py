from datetime import timedelta

import pytest
from helpers import START

from edge_sim.common.config import NewsAdjustCfg
from edge_sim.common.schemas import Match, NewsSignal, Sport
from edge_sim.odds.candidates import could_clear_edge
from edge_sim.odds.news_adjust import adjust_for_news, apply_shift, news_shift

CFG = NewsAdjustCfg()
MATCH = Match(match_id="M1", league="T", sport=Sport.SOCCER, kickoff=START, home_team="A", away_team="B")
PROBS = {"home": 0.5, "draw": 0.25, "away": 0.25}


def signal(team, impact, confidence=1.0, hours_before=5):
    return NewsSignal(match_id="M1", team=team, impact=impact, confidence=confidence,
                      as_of=START - timedelta(hours=hours_before))


def test_shift_is_capped_at_three_points():
    assert news_shift(signal("A", 2), signal("B", -2), CFG) == pytest.approx(0.03)
    assert news_shift(signal("A", -2), signal("B", 2), CFG) == pytest.approx(-0.03)


def test_shift_scales_with_confidence():
    assert news_shift(signal("A", -1, 0.5), None, CFG) == pytest.approx(-0.0075)


def test_draw_unchanged_and_probabilities_still_sum_to_one():
    adjusted, shift, used = adjust_for_news(PROBS, MATCH, [signal("A", -2)], START, CFG)
    assert shift == pytest.approx(-0.03)
    assert adjusted == pytest.approx({"home": 0.47, "draw": 0.25, "away": 0.28})
    assert sum(adjusted.values()) == pytest.approx(1)
    assert len(used) == 1


def test_signal_published_after_cutoff_is_ignored():
    late = signal("A", -2, hours_before=-1)
    _, shift, used = adjust_for_news(PROBS, MATCH, [late], START, CFG)
    assert shift == 0 and used == []


def test_signal_without_timestamp_is_ignored_when_cutoff_given():
    undated = NewsSignal(match_id="M1", team="A", impact=-2, confidence=1)
    assert adjust_for_news(PROBS, MATCH, [undated], START, CFG)[1] == 0


def test_latest_signal_wins():
    older, newer = signal("A", -2, hours_before=30), signal("A", 0, hours_before=2)
    assert adjust_for_news(PROBS, MATCH, [older, newer], START, CFG)[1] == 0


def test_probability_never_goes_below_zero():
    adjusted = apply_shift({"home": 0.999, "away": 0.001}, 0.03)
    assert adjusted["away"] >= 0.001 - 1e-12 and sum(adjusted.values()) == pytest.approx(1)


def test_token_prefilter():
    prices = {"home": 1.80, "draw": 3.4, "away": 4.5}
    assert could_clear_edge({"home": 0.56, "draw": 0.24, "away": 0.20}, prices, 0.03, 0.04)
    assert not could_clear_edge({"home": 0.50, "draw": 0.28, "away": 0.18}, prices, 0.03, 0.04)


def test_news_is_skipped_when_the_edge_stays_above_the_maximum():
    prices = {"home": 2.0, "draw": 3.6, "away": 3.9}
    slightly_high, far_too_high = ({"home": p, "draw": 0.2, "away": 0.8 - p} for p in (0.61, 0.65))
    assert could_clear_edge(slightly_high, prices, 0.03, 0.04, 0.20), "berita buruk masih bisa menurunkannya"
    assert not could_clear_edge(far_too_high, prices, 0.03, 0.04, 0.20)
    assert could_clear_edge(far_too_high, prices, 0.03, 0.04)
