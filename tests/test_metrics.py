import pytest

from edge_sim.evaluation.metrics import bootstrap_roi, brier, calibration, max_drawdown, verdict


def test_max_drawdown():
    assert max_drawdown([100, 120, 90, 110, 60, 130]) == pytest.approx(0.5)
    assert max_drawdown([100, 110, 120]) == 0
    assert max_drawdown([]) == 0


def test_brier_multiclass():
    perfect = [{"home": 1.0, "away": 0.0}]
    assert brier(perfect, ["home"]) == 0
    assert brier(perfect, ["away"]) == 2
    assert brier([{"home": 0.5, "away": 0.5}], ["home"]) == pytest.approx(0.5)
    assert brier([], []) is None


def test_calibration_bins_cover_all_probabilities():
    rows = calibration([{"home": 1.0, "away": 0.0}, {"home": 0.55, "away": 0.45}], ["home", "away"])
    assert sum(row["n"] for row in rows) == 4
    assert all(0 <= row["p_mean"] <= 1 and 0 <= row["observed"] <= 1 for row in rows)


def test_bootstrap_interval_brackets_roi():
    stakes = [100.0] * 50
    pnls = [150.0, -100.0] * 25
    low, high = bootstrap_roi(stakes, pnls)
    assert low < 0.25 < high
    assert bootstrap_roi([100.0], [10.0]) == (None, None)


def _summary(**overrides):
    base = {"n_bets": 500, "clv_fair_mean": 0.02, "roi_ci_low": 0.01, "brier_model_vs_closing": 0.55,
            "brier_closing": 0.56}
    return {**base, **overrides}


def test_verdict_levels():
    assert verdict(_summary())["level"] == "good"
    assert verdict(_summary(n_bets=0))["level"] == "warning"
    assert verdict(_summary(n_bets=50))["title"] == "Sampel terlalu kecil untuk disimpulkan"
    # ROI boleh positif, tetapi tanpa CLV tidak ada klaim edge.
    assert verdict(_summary(clv_fair_mean=-0.01))["level"] == "bad"
    assert verdict(_summary(roi_ci_low=-0.03))["level"] == "warning"
    assert "Brier" in verdict(_summary(brier_model_vs_closing=0.6))["detail"]
