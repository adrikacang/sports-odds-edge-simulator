from datetime import date

import pytest
from helpers import candidate
from pydantic import ValidationError

from edge_sim.common.config import RiskCfg
from edge_sim.decision.engine import DecisionEngine
from edge_sim.decision.risk import DayState, size_stake

CFG = RiskCfg(min_stake=10_000, max_stake_pct=0.02, max_daily_exposure_pct=0.06)
BANK = 10_000_000


def day(exposure=0.0, pnl=0.0, start=BANK):
    return DayState(date(2026, 1, 1), start, exposure, pnl)


def test_quarter_kelly_stake_rounded_down():
    assert size_stake(0.56, 1.90, CFG, day(), BANK, BANK) == (177_700.0, "ok")


def test_maximum_two_percent_per_bet():
    assert size_stake(0.80, 2.0, CFG, day(), BANK, BANK) == (200_000.0, "ok")


def test_daily_exposure_trims_then_blocks():
    assert size_stake(0.80, 2.0, CFG, day(exposure=500_000), BANK, BANK) == (100_000.0, "ok")
    assert size_stake(0.80, 2.0, CFG, day(exposure=600_000), BANK, BANK) == (0.0, "exposure")


def test_daily_stop_loss_at_five_percent():
    assert size_stake(0.80, 2.0, CFG, day(pnl=-500_000), BANK, BANK) == (0.0, "stop_loss")
    assert size_stake(0.80, 2.0, CFG, day(pnl=-499_900), BANK, BANK)[1] == "ok"


def test_stake_shrinks_after_losses_within_the_day():
    assert size_stake(0.80, 2.0, CFG, day(), 9_000_000, 9_000_000) == (180_000.0, "ok")


def test_below_minimum_stake_is_skipped():
    assert size_stake(0.56, 1.90, CFG, day(start=100_000), 100_000, 100_000) == (0.0, "stake")


def test_current_rules_with_one_million_rupiah():
    """Aturan pengguna per 2 Januari 2027: modal Rp1 juta, minimum Rp5.000, maksimum 10% per taruhan, 20% per hari."""
    cfg, bank = RiskCfg(), 1_000_000
    today = day(start=bank)
    assert size_stake(0.30, 3.5, cfg, today, bank, bank) == (5_000.0, "ok")
    too_small = (0.298, 3.5)  # 0,43% modal
    assert size_stake(*too_small, cfg, today, bank, bank) == (0.0, "stake")
    assert size_stake(*too_small, cfg, day(start=bank, exposure=200_000), bank, bank) == (0.0, "stake")
    assert size_stake(0.58, 2.0, cfg, today, bank, bank) == (40_000.0, "ok")  # batas 2% yang lama: 20.000
    assert size_stake(0.80, 2.0, cfg, today, bank, bank) == (100_000.0, "ok")  # Kelly 15%, dipangkas ke 10%
    assert size_stake(0.80, 2.0, cfg, day(start=bank, exposure=150_000), bank, bank) == (50_000.0, "ok")
    assert size_stake(0.80, 2.0, cfg, day(start=bank, exposure=196_000), bank, bank) == (0.0, "exposure")


def test_no_available_cash():
    assert size_stake(0.80, 2.0, CFG, day(), BANK, 0) == (0.0, "cash")


@pytest.mark.parametrize(
    "override",
    [
        {"max_stake_pct": 0.11},
        {"max_daily_exposure_pct": 0.21},
        {"daily_stop_loss_pct": 0.20},
        {"kelly_fraction": 0.5},
        {"min_edge": 0.01},
        {"max_edge": 0.04},
        {"min_confidence": 0.3},
    ],
)
def test_spec_limits_cannot_be_loosened(override):
    with pytest.raises(ValidationError):
        RiskCfg(**override)


def test_engine_enforces_daily_exposure_across_matches():
    candidates = [candidate(f"M{i}", p=0.8, odds=2.0, minutes=i) for i in range(5)]
    state = day()
    decisions = DecisionEngine(CFG).decide(candidates, state, BANK, BANK)
    assert [d.stake for d in decisions] == [200_000.0, 200_000.0, 200_000.0, 0.0, 0.0]
    assert decisions[-1].reason_code == "exposure"
    assert state.exposure == 600_000


def test_engine_requires_edge_and_confidence():
    engine = DecisionEngine(CFG)
    low_edge = engine.decide([candidate(p=0.54, odds=1.90)], day(), BANK, BANK)[0]
    assert (low_edge.action, low_edge.reason_code, low_edge.stake) == ("skip", "edge", 0)
    unsure = engine.decide([candidate(p=0.60, odds=1.90, confidence=0.5)], day(), BANK, BANK)[0]
    assert unsure.reason_code == "confidence"


def test_engine_skips_the_whole_match_when_one_edge_is_suspiciously_large():
    """Espanyol-Barcelona 2 Januari 2027: model 12,2%, pasar 5,6%, odds 14,25, edge 74%."""
    engine = DecisionEngine(RiskCfg(max_edge=0.20))
    options = [candidate(selection="home", p=0.1224, odds=14.25), candidate(selection="draw", p=0.13, odds=8.5)]
    decision, = engine.decide(options, day(), BANK, BANK)
    assert (decision.action, decision.reason_code, decision.selection) == ("skip", "max_edge", "home")
    assert "74.4%" in decision.alasan and "20%" in decision.alasan
    assert engine.decide([options[1]], day(), BANK, BANK)[0].action == "bet", "edge 10,5% masih dalam rentang"
    assert DecisionEngine(RiskCfg()).decide(options, day(), BANK, BANK)[0].action == "bet", "tanpa batas"


def test_engine_places_at_most_one_bet_per_match():
    options = [candidate(selection="home", p=0.55, odds=2.0), candidate(selection="away", p=0.30, odds=4.0)]
    decisions = DecisionEngine(CFG).decide(options, day(), BANK, BANK)
    assert len(decisions) == 1
    assert decisions[0].selection == "away"  # edge 20% lebih besar dari 10%


def test_engine_skips_duplicate_and_stop_loss():
    engine = DecisionEngine(CFG)
    dup = engine.decide([candidate(p=0.8, odds=2.0)], day(), BANK, BANK, already_bet={"M1"})[0]
    assert dup.reason_code == "duplicate"
    stopped = engine.decide([candidate(p=0.8, odds=2.0)], day(pnl=-600_000), BANK, BANK)[0]
    assert stopped.reason_code == "stop_loss"


def test_decision_output_has_spec_fields():
    out = DecisionEngine(CFG).decide([candidate(p=0.56, odds=1.90)], day(), BANK, BANK)[0].model_dump()
    for key in ("match_id", "market", "odds", "p_model", "edge", "stake", "alasan"):
        assert key in out
    assert out["market"] == "1X2" and out["action"] == "bet"
