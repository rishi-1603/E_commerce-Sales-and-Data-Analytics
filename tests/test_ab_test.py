"""
test_ab_test.py -- pins the A/B framework against known answers

The framework is easy to get subtly wrong in ways that still produce a
number: an interval with the two gap pairs swapped, a sample-size formula
that forgets the pooled variance, or an SRM check that annotates the result
instead of suppressing it. These tests check the maths against closed-form
answers and against statsmodels, then check the simulation report's
qualitative claims.

Run:  python -m pytest tests/test_ab_test.py -v
"""
import json
import os
import sys

import pytest
from statsmodels.stats.proportion import (
    confint_proportions_2indep,
    proportions_ztest,
)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "python", "experiments"))

REPORT = os.path.join(BASE, "reports", "ab_test_simulation.json")
REPORT_MD = os.path.join(BASE, "reports", "ab_test_simulation.md")


def _module():
    import ab_test
    return ab_test


@pytest.fixture(scope="module")
def report():
    """Build fresh. The committed JSON is checked against this separately."""
    return _module().build()


def test_required_n_matches_the_design_doc():
    """The win-back design says ~220/arm for +13.3 pp at 38.8%."""
    n_control, n_treatment = _module().required_n(0.388, 0.133)
    assert 218 <= n_control <= 221
    assert n_control == n_treatment


def test_required_n_handles_unequal_allocation():
    """Dropping the /ratio term in the second variance is invisible at ratio=1."""
    mod = _module()
    assert mod.required_n(0.388, 0.133, ratio=2) == (165, 329)
    assert mod.required_n(0.388, 0.133, ratio=0.5) == (327, 164)
    with pytest.raises(ValueError):
        mod.required_n(0.388, 0.133, ratio=0)


def test_mde_inverts_sample_size():
    mod = _module()
    mde = mod.detectable_mde(0.388, 220)
    assert abs(mde - 0.133) < 0.003
    assert mod.required_n(0.388, mde)[0] <= 220


def test_mde_inverts_sample_size_with_unequal_allocation():
    mod = _module()
    mde = mod.detectable_mde(0.388, 165, ratio=2)
    assert mde == pytest.approx(0.133, abs=5e-4)
    assert mod.required_n(0.388, mde, ratio=2)[0] <= 165


def test_test_statistic_matches_statsmodels():
    mod = _module()
    result = mod.analyze((220, 85), (220, 115))
    count = [115, 85]
    nobs = [220, 220]
    z_stat, p_value = proportions_ztest(count, nobs)
    assert abs(result["z_statistic"] - z_stat) < 1e-3
    assert abs(result["p_value"] - p_value) < 1e-9


def test_newcombe_matches_statsmodels():
    """Reference comparison. A swapped-gap interval still looks plausible."""
    mod = _module()
    low, high = mod.newcombe_interval(85, 220, 115, 220)
    ref_low, ref_high = confint_proportions_2indep(
        115, 220, 85, 220, method="newcomb"
    )
    assert low == pytest.approx(ref_low, abs=1e-6)
    assert high == pytest.approx(ref_high, abs=1e-6)


def test_newcombe_keeps_width_at_zero_and_one():
    """The swapped version collapses to [1, 1] here, exactly like Wald."""
    low, high = _module().newcombe_interval(0, 10, 10, 10)
    assert (low, high) == pytest.approx((0.6075, 1.0), abs=1e-3)
    assert high - low > 0.3


def test_designed_lift_is_significant():
    result = _module().analyze((220, 85), (220, 115))
    assert result["p_value"] < 0.05
    assert result["ci_95"][0] > 0
    assert result["significant"] is True


def test_null_lift_is_not_significant():
    result = _module().analyze((220, 85), (220, 86))
    assert result["p_value"] > 0.05
    assert result["ci_95"][0] < 0 < result["ci_95"][1]
    assert result["significant"] is False


def test_srm_blocks_a_lopsided_split(report):
    """The outcome fields must be absent, not merely labelled untrustworthy."""
    broken = report["scenarios"][2]["example"]
    assert broken["srm"]["p_value"] < 0.001
    assert broken["srm"]["passed"] is False
    assert broken["decision_ready"] is False
    for field in ("p_value", "ci_95", "z_statistic", "significant", "relative_lift"):
        assert field not in broken, "%s must not be reported on a broken split" % field
    assert "no outcome comparison is reported" in broken["note"]

    with open(REPORT_MD, encoding="utf-8") as f:
        text = f.read()
    srm_section = text.split("**Broken allocation")[1]
    assert "significant at 0.05: True" not in srm_section
    assert "Do not use this allocation" in srm_section


def test_srm_uses_one_degree_of_freedom():
    """257/184 fails at df=1 (p=5.1e-4) and would pass at df=2 (p=2.4e-3)."""
    assert _module().srm_check(257, 184)["passed"] is False


def test_srm_accepts_a_balanced_split():
    result = _module().analyze((220, 85), (221, 115))
    assert result["srm"]["passed"] is True
    assert result["decision_ready"] is True
    assert result["note"] is None
    assert "p_value" in result


def test_zero_baseline_does_not_divide_by_zero():
    result = _module().analyze((100, 0), (100, 10))
    assert result["relative_lift"] is None
    assert result["absolute_lift"] == pytest.approx(0.10)


def test_invalid_inputs_are_refused():
    mod = _module()
    with pytest.raises(ValueError):
        mod.required_n(0.388, 0.0)
    with pytest.raises(ValueError):
        mod.analyze((220, 221), (220, 115))
    with pytest.raises(ValueError):
        mod.srm_check(0, 0)
    with pytest.raises(ValueError):
        mod.simulate(0.388, -0.1, 220)


def test_report_is_labelled_simulated(report):
    assert "SIMULATED" in report["status"]
    assert "No customer was contacted" in report["disclaimer"]
    assert all(s["simulated"] is True for s in report["scenarios"])
    with open(REPORT_MD, encoding="utf-8") as f:
        text = f.read()
    assert "**SIMULATED EXPERIMENT.**" in text
    assert "not a real campaign" in text


def test_committed_report_is_current(report):
    """A stale checked-in artifact would pass every other report test."""
    assert os.path.exists(REPORT), "run python/experiments/ab_test.py first"
    with open(REPORT, encoding="utf-8") as f:
        committed = json.load(f)
    assert committed == json.loads(json.dumps(report))


def test_report_has_three_labelled_scenarios(report):
    scenarios = report["scenarios"]
    assert report["design"]["randomization_unit"] == "customer"
    assert len(scenarios) == 3
    assert [s["id"] for s in scenarios] == [
        "null_effect", "designed_lift", "srm_broken"
    ]
    for scenario in scenarios:
        assert scenario["label"]
        assert scenario["expectation"]


def test_simulation_behaves_like_the_theory(report):
    null = report["scenarios"][0]["simulation"]
    designed = report["scenarios"][1]["simulation"]

    assert abs(null["rejection_rate"] - 0.05) <= 0.012
    assert abs(designed["rejection_rate"] - 0.80) <= 0.03

    assert 0.93 <= null["ci_coverage"] <= 0.96
    assert 0.93 <= designed["ci_coverage"] <= 0.96
