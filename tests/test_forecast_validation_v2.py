"""
test_forecast_validation_v2.py -- forecast validation V2 cannot drift.

Pins reports/forecast_validation_v2.json (written by
scripts/forecast_validation_v2.py) and checks that the dev/confirmation split
is real, model selection happens on dev only, and confirmation metrics are
reported on held-out months.

Run:  python -m pytest tests/test_forecast_validation_v2.py -v
"""
import json
import os
import sys

import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))

METRICS_PATH = os.path.join(BASE, "reports", "forecast_validation_v2.json")


@pytest.fixture(scope="module")
def metrics():
    assert os.path.exists(METRICS_PATH), \
        "reports/forecast_validation_v2.json missing — run scripts/forecast_validation_v2.py"
    with open(METRICS_PATH, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def recomputed(metrics):
    import forecast_validation_v2 as fv
    m, _ = fv.run_validation()
    return m


# ── Reproducibility ─────────────────────────────────────────────────────
def test_recomputation_matches_committed_json(metrics, recomputed):
    assert recomputed["n_dev"] == metrics["n_dev"] == 30
    assert recomputed["n_confirm"] == metrics["n_confirm"] == 6
    assert recomputed["model_selection"]["selected_model"] == \
        metrics["model_selection"]["selected_model"]
    assert recomputed["confirmation"]["overall_mase"] == pytest.approx(
        metrics["confirmation"]["overall_mase"], abs=0.05)
    assert recomputed["conformal_intervals"]["observed_coverage"] == pytest.approx(
        metrics["conformal_intervals"]["observed_coverage"], abs=0.05)


# ── Split integrity ─────────────────────────────────────────────────────
def test_dev_confirm_split(metrics):
    assert metrics["n_months"] == 36
    assert metrics["n_dev"] == 30
    assert metrics["n_confirm"] == 6
    assert len(metrics["dev_months"]) == 30
    assert len(metrics["confirm_months"]) == 6
    # confirmation months must not overlap development months
    dev_set = set(metrics["dev_months"])
    confirm_set = set(metrics["confirm_months"])
    assert dev_set.isdisjoint(confirm_set)


# ── Selection happened on dev only ──────────────────────────────────────
def test_selection_on_dev_window(metrics):
    sel = metrics["model_selection"]
    assert sel["development_window_months"] == 30
    assert sel["selected_model"] in metrics["model_selection"]["dev_results"]
    # every candidate was scored on dev
    assert set(sel["dev_results"].keys()) >= {"naive_last", "drift", "ensemble"}
    # selection rule is dev-only MASE
    best = min(sel["dev_results"], key=lambda n: sel["dev_results"][n]["overall_mase"])
    assert sel["selected_model"] == best


# ── Confirmation metrics present ────────────────────────────────────────
def test_confirmation_metrics(metrics):
    conf = metrics["confirmation"]
    assert conf["model_used"] == metrics["model_selection"]["selected_model"]
    assert conf["fit_on_dev_months"] == 30
    assert conf["locked_months"] == 6
    assert conf["overall_mae"] > 0
    assert conf["overall_mase"] > 0
    assert conf["overall_wape"] > 0
    assert len(conf["by_month"]) == 6
    # one row per confirmation month, horizons 1..6
    assert [r["horizon"] for r in conf["by_month"]] == [1, 2, 3, 4, 5, 6]


# ── Conformal intervals ─────────────────────────────────────────────────
def test_conformal_intervals(metrics):
    ci = metrics["conformal_intervals"]
    assert ci["level"] == 0.90
    assert ci["calibration_horizons"] == [1, 2, 3]
    # calibration sample size reported per horizon
    for h in (1, 2, 3):
        assert f"h{h}" in ci["calibration_sample_by_horizon"]
        assert ci["calibration_sample_by_horizon"][f"h{h}"] >= 0
    # observed coverage is a real fraction, not a guaranteed 95%
    assert 0.0 <= ci["observed_coverage"] <= 1.0
    assert ci["n_checked"] == 3  # horizons h1-h3 on confirmation
    assert ci["n_covered"] <= ci["n_checked"]
    # every interval row has bounds and an actual
    for h in (1, 2, 3):
        iv = ci["intervals"]["h" + str(h)]
        assert iv["lower"] <= iv["upper"]
        assert iv["covered"] in (True, False)
        assert "actual" in iv and "half_width" in iv


# ── No re-selection after seeing confirmation ───────────────────────────
def test_model_not_retrained_on_confirmation(metrics):
    sel = metrics["model_selection"]
    conf = metrics["confirmation"]
    # the confirmation model equals the dev-selected model
    assert conf["model_used"] == sel["selected_model"]
    # confirmation fit used dev months, not confirmation months
    assert conf["fit_on_dev_months"] == sel["development_window_months"]
