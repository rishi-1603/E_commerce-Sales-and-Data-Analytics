"""
ab_test.py -- a small, reusable A/B testing framework

Everything here works on a binary outcome per randomization unit: converted or
not, retained or not, purchased again or not. The unit is a customer, not an
order, because two orders from the same customer are not independent.

What it gives you:

  * required_n()      -- sample size per arm for a target lift
  * detectable_mde()  -- the smallest lift a given sample can detect
  * analyze()         -- rates, absolute and relative lift, 95% CI, p-value
  * srm_check()       -- sample-ratio-mismatch test, run before reading results

The confidence interval is Newcombe's hybrid score interval, which behaves at
0% and 100% where the textbook Wald interval collapses to zero width.

This module does not run experiments. The CLI at the bottom simulates three
scenarios so the maths can be checked against known answers:

  1. no effect, 220 per arm      -> ~5% false positives, CI covers 0 ~95%
  2. +13.3 pp, 220 per arm       -> ~80% power, CI covers the true lift ~95%
  3. a broken 300/141 split      -> SRM fails, no outcome is computed

Every simulated number is labelled as such in the output. No real customer was
contacted to produce any of it.
"""
import json
import math
import os

import numpy as np
from scipy import stats

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPORTS = os.path.join(BASE, "reports")

# Design inputs come from docs/experiment_design_winback.md. The cooling-off
# segment repeats at 38.8% and the core pool holds 441 customers, so 220/arm is
# what the business can actually randomize.
BASELINE = 0.388
POOL = 441
DESIGN_LIFT = 0.133
TRIALS = 2000
SEED = 20261203


def _z_crit(alpha):
    return float(stats.norm.ppf(1 - alpha / 2))


def _check_proportion(value, name):
    if not 0.0 <= value <= 1.0:
        raise ValueError("%s must be between 0 and 1, got %r" % (name, value))


def required_n(baseline, mde_abs, alpha=0.05, power=0.8, ratio=1.0):
    """Sample size per arm for a two-proportion z-test.

    ratio is treatment size / control size. Returns (n_control, n_treatment),
    rounded up, using the pooled-variance formula from the experiment design.
    """
    _check_proportion(baseline, "baseline")
    if mde_abs <= 0:
        raise ValueError("mde_abs must be positive, got %r" % mde_abs)
    _check_proportion(baseline + mde_abs, "baseline + mde_abs")
    if ratio <= 0:
        raise ValueError("ratio must be positive, got %r" % ratio)

    p1 = baseline
    p2 = baseline + mde_abs
    pbar = (p1 + ratio * p2) / (1 + ratio)
    z_a = _z_crit(alpha)
    z_b = float(stats.norm.ppf(power))

    term1 = z_a * math.sqrt(pbar * (1 - pbar) * (1 + 1 / ratio))
    term2 = z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2) / ratio)
    n_control = (term1 + term2) ** 2 / mde_abs ** 2
    return int(math.ceil(n_control)), int(math.ceil(n_control * ratio))


def detectable_mde(baseline, n_control, alpha=0.05, power=0.8, ratio=1.0):
    """The smallest absolute lift whose required sample does not exceed n_control.

    Solves required_n(baseline, mde) <= n_control by bisection. No closed form
    exists once the two arms have different variances, so this avoids pretending
    one does. Returns the upper end of the final bracket, which keeps the
    returned value on the feasible side of the boundary.
    """
    if n_control <= 0:
        raise ValueError("n_control must be positive, got %r" % n_control)

    def gap(mde):
        return required_n(baseline, mde, alpha, power, ratio)[0] - n_control

    lo, hi = 1e-9, 1.0 - baseline - 1e-9
    if gap(lo) < 0:
        return lo
    if gap(hi) > 0:
        return hi
    for _ in range(100):
        mid = (lo + hi) / 2
        if gap(mid) > 0:
            lo = mid
        else:
            hi = mid
    return hi


def wilson_interval(successes, n, alpha=0.05):
    """Wilson score interval for one proportion."""
    if n <= 0:
        raise ValueError("n must be positive, got %r" % n)
    if not 0 <= successes <= n:
        raise ValueError("successes must be in [0, n], got %r of %r" % (successes, n))
    z = _z_crit(alpha)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def newcombe_interval(successes_c, n_c, successes_t, n_t, alpha=0.05):
    """Newcombe hybrid score interval for the difference p_t - p_c.

    Method 10 from Newcombe (1998). The gap pairs are not symmetric: the lower
    bound uses the treatment's distance from its own lower limit plus the
    control's distance from its upper limit, and the upper bound mirrors that.
    Swapping them still produces a plausible-looking interval, and at 0%/100%
    it collapses to zero width -- which is the exact failure this method exists
    to avoid. Hence the reference-value tests.
    """
    l_c, u_c = wilson_interval(successes_c, n_c, alpha)
    l_t, u_t = wilson_interval(successes_t, n_t, alpha)
    p_c = successes_c / n_c
    p_t = successes_t / n_t
    diff = p_t - p_c
    lower = diff - math.sqrt((p_t - l_t) ** 2 + (u_c - p_c) ** 2)
    upper = diff + math.sqrt((u_t - p_t) ** 2 + (p_c - l_c) ** 2)
    return max(-1.0, lower), min(1.0, upper)


def srm_check(n_control, n_treatment, expected_control_share=0.5, alpha=0.001):
    """Chi-square sample-ratio-mismatch test on the allocation itself.

    alpha is deliberately strict (0.001). A false SRM alarm blocks a valid
    experiment, but a missed one makes every downstream number untrustworthy.
    """
    if n_control < 0 or n_treatment < 0:
        raise ValueError("arm sizes cannot be negative")
    total = n_control + n_treatment
    if total == 0:
        raise ValueError("no observations")
    if not 0 < expected_control_share < 1:
        raise ValueError("expected_control_share must be between 0 and 1")

    expected_c = total * expected_control_share
    expected_t = total - expected_c
    chi2 = (n_control - expected_c) ** 2 / expected_c
    chi2 += (n_treatment - expected_t) ** 2 / expected_t
    p_value = float(stats.chi2.sf(chi2, df=1))
    return {
        "expected_control_share": expected_control_share,
        "chi2": round(float(chi2), 4),
        "p_value": p_value,
        "alpha": alpha,
        "passed": p_value >= alpha,
    }


def analyze(control, treatment, alpha=0.05, expected_control_share=0.5,
            srm_alpha=0.001):
    """Compare two arms. control and treatment are (n, successes) tuples.

    SRM is checked first. If the allocation is wrong, the inferential fields
    are omitted entirely rather than reported next to a warning: a p-value on a
    broken split will be quoted, and a warning label does not survive copying.
    The arm rates and the SRM verdict are still returned.
    """
    n_c, k_c = control
    n_t, k_t = treatment
    for n, k, name in ((n_c, k_c, "control"), (n_t, k_t, "treatment")):
        if n <= 0:
            raise ValueError("%s n must be positive" % name)
        if not 0 <= k <= n:
            raise ValueError("%s successes must be in [0, n]" % name)

    p_c = k_c / n_c
    p_t = k_t / n_t
    diff = p_t - p_c
    srm = srm_check(n_c, n_t, expected_control_share, srm_alpha)

    result = {
        "control": {"n": n_c, "successes": k_c, "rate": round(p_c, 6)},
        "treatment": {"n": n_t, "successes": k_t, "rate": round(p_t, 6)},
        "absolute_lift": round(diff, 6),
        "srm": srm,
        "decision_ready": srm["passed"],
        "note": None if srm["passed"] else (
            "The arms are not the sizes the design promised. Investigate "
            "randomization and rerun; no outcome comparison is reported."
        ),
    }
    if not srm["passed"]:
        return result

    # Pooled variance is the standard test under H0: both arms share one rate.
    p_pool = (k_c + k_t) / (n_c + n_t)
    se_pooled = math.sqrt(p_pool * (1 - p_pool) * (1 / n_c + 1 / n_t))
    z_stat = diff / se_pooled if se_pooled else 0.0
    p_value = float(2 * stats.norm.sf(abs(z_stat)))
    ci_low, ci_high = newcombe_interval(k_c, n_c, k_t, n_t, alpha)

    result.update({
        "relative_lift": round(diff / p_c, 6) if p_c else None,
        "ci_95": [round(ci_low, 6), round(ci_high, 6)],
        "z_statistic": round(float(z_stat), 4),
        "p_value": p_value,
        "significant": p_value < alpha,
    })
    return result


def _wilson_vec(successes, n, z):
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return centre - half, centre + half


def simulate(baseline, lift_abs, n_per_arm, trials=TRIALS, seed=SEED, alpha=0.05):
    """Run many two-arm experiments and measure how the test behaves.

    Returns the share of trials that reject H0 and the share whose 95% interval
    covers the true lift. Those two numbers are the empirical power and
    coverage, which is a stronger check than trusting the formula.
    """
    _check_proportion(baseline, "baseline")
    if lift_abs < 0:
        raise ValueError("lift_abs must be non-negative; this is a one-sided design")
    _check_proportion(baseline + lift_abs, "baseline + lift_abs")
    if n_per_arm <= 0 or trials <= 0:
        raise ValueError("n_per_arm and trials must be positive")

    rng = np.random.default_rng(seed)
    k_c = rng.binomial(n_per_arm, baseline, trials)
    k_t = rng.binomial(n_per_arm, baseline + lift_abs, trials)

    p_c = k_c / n_per_arm
    p_t = k_t / n_per_arm
    diff = p_t - p_c
    p_pool = (k_c + k_t) / (2 * n_per_arm)
    se = np.sqrt(p_pool * (1 - p_pool) * (2 / n_per_arm))
    with np.errstate(divide="ignore", invalid="ignore"):
        z_stat = np.where(se > 0, diff / se, 0.0)
    p_value = 2 * stats.norm.sf(np.abs(z_stat))

    z = _z_crit(alpha)
    l_c, u_c = _wilson_vec(k_c, n_per_arm, z)
    l_t, u_t = _wilson_vec(k_t, n_per_arm, z)
    # Same asymmetric pairing as newcombe_interval; keep the two in step.
    lower = diff - np.sqrt((p_t - l_t) ** 2 + (u_c - p_c) ** 2)
    upper = diff + np.sqrt((u_t - p_t) ** 2 + (p_c - l_c) ** 2)

    return {
        "trials": trials,
        "seed": seed,
        "n_per_arm": n_per_arm,
        "baseline": baseline,
        "true_lift": lift_abs,
        "rejection_rate": round(float(np.mean(p_value < alpha)), 4),
        "ci_coverage": round(float(np.mean((lower <= lift_abs) & (lift_abs <= upper))), 4),
        "mean_estimate": round(float(np.mean(diff)), 6),
    }


def build():
    n_control, n_treatment = required_n(BASELINE, DESIGN_LIFT)
    mde = detectable_mde(BASELINE, POOL // 2)

    null = simulate(BASELINE, 0.0, POOL // 2)
    designed = simulate(BASELINE, DESIGN_LIFT, POOL // 2)

    # A split that randomization would almost never produce: 300/141 out of 441.
    # The outcome below looks like a win, which is exactly why the allocation is
    # checked first and the outcome fields are left out when it fails.
    broken = analyze((300, 116), (141, 73))

    return {
        "status": "SIMULATED EXPERIMENT - NOT A REAL CAMPAIGN",
        "disclaimer": (
            "Every number in this report comes from synthetic binomial draws. "
            "No customer was contacted, no offer was sent, and no revenue was "
            "earned or lost. The point is to show the framework's behaviour "
            "against known answers."
        ),
        "design": {
            "baseline_rate": BASELINE,
            "pool_size": POOL,
            "n_per_arm": POOL // 2,
            "target_lift": DESIGN_LIFT,
            "required_n_per_arm": n_control,
            "detectable_mde_at_pool": round(mde, 6),
            "alpha": 0.05,
            "power": 0.8,
            "trials": TRIALS,
            "randomization_unit": "customer",
            "source": "docs/experiment_design_winback.md",
        },
        "scenarios": [
            {
                "id": "null_effect",
                "simulated": True,
                "label": "No effect: both arms repeat at 38.8%",
                "expectation": "about 5% false positives; interval covers 0 about 95% of the time",
                "simulation": null,
                "example": analyze((220, 85), (220, 86)),
            },
            {
                "id": "designed_lift",
                "simulated": True,
                "label": "Designed effect: 38.8% vs 52.1% (+13.3 pp)",
                "expectation": "about 80% power at 220 per arm; interval covers the true lift about 95% of the time",
                "simulation": designed,
                "example": analyze((220, 85), (220, 115)),
            },
            {
                "id": "srm_broken",
                "simulated": True,
                "label": "Broken allocation: 300 control vs 141 treatment",
                "expectation": "SRM fails at alpha 0.001; no outcome is computed",
                "simulation": None,
                "example": broken,
            },
        ],
        "limitations": [
            "Binary outcome only; revenue per customer needs a different test.",
            "Fixed horizon; the reported p-values are not valid after peeking.",
            "Independent units assumed; one row per customer, not per order.",
            "No covariate adjustment in the headline test.",
        ],
    }


def write_markdown(report, path):
    d = report["design"]
    lines = []
    a = lines.append

    a("# A/B Test Framework - Simulated Validation")
    a("")
    a("> **SIMULATED EXPERIMENT.** Every figure below comes from synthetic")
    a("> binomial draws, not a real campaign. No customer was contacted, no")
    a("> offer was sent, and no revenue was earned or lost. The report exists")
    a("> to show how the framework behaves against known answers.")
    a("")
    a("## Design")
    a("")
    a(f"- Randomization unit: **{d['randomization_unit']}** (orders from one")
    a("  customer are not independent, so they cannot be the unit)")
    a(f"- Baseline repeat rate: **{d['baseline_rate'] * 100:.1f}%**, measured")
    a("  from the cooling-off segment in `docs/experiment_design_winback.md`")
    a(f"- Pool: **{d['pool_size']}** customers, **{d['n_per_arm']} per arm**")
    a(f"- Target lift: **+{d['target_lift'] * 100:.1f} pp**")
    a(f"- Minimum sample size for that lift: **{d['required_n_per_arm']} per arm**")
    a(f"- Smallest lift this pool can detect: **+{d['detectable_mde_at_pool'] * 100:.1f} pp**")
    a(f"- alpha = {d['alpha']}, power = {d['power']}")
    a("")
    a("The interval is Newcombe's hybrid score interval. It stays sensible at")
    a("0% and 100%, where the textbook Wald interval has zero width.")
    a("")
    a("## Three scenarios")
    a("")
    a("| Scenario | What happens | Rejection rate | CI coverage |")
    a("|---|---|---|---|")
    for s in report["scenarios"]:
        sim = s["simulation"]
        if sim is None:
            ex = s["example"]
            rate = "n/a"
            coverage = "n/a"
            outcome = "SRM fails (p = %.2g); no outcome computed" % ex["srm"]["p_value"]
        else:
            rate = "%.1f%%" % (sim["rejection_rate"] * 100)
            coverage = "%.1f%%" % (sim["ci_coverage"] * 100)
            outcome = s["expectation"]
        a(f"| {s['label']} | {outcome} | {rate} | {coverage} |")
    a("")
    a("Rejection rate is the share of %s simulated trials with p < 0.05. In the" % f"{d['trials']:,}")
    a("null scenario that is the false-positive rate; in the designed scenario it")
    a("is power. CI coverage is the share of trials whose 95% interval contains")
    a("the true lift.")
    a("")
    a("### Readouts from one seeded draw")
    a("")
    for s in report["scenarios"]:
        ex = s["example"]
        a(f"**{s['label']}**")
        a("")
        a(f"- control: {ex['control']['successes']} of {ex['control']['n']} "
          f"({ex['control']['rate'] * 100:.1f}%)")
        a(f"- treatment: {ex['treatment']['successes']} of {ex['treatment']['n']} "
          f"({ex['treatment']['rate'] * 100:.1f}%)")
        if ex["decision_ready"]:
            a(f"- absolute lift: {ex['absolute_lift'] * 100:+.1f} pp, "
              f"95% CI [{ex['ci_95'][0] * 100:+.1f}, {ex['ci_95'][1] * 100:+.1f}] pp")
            p_text = "p < 0.0001" if ex["p_value"] < 0.0001 else "p = %.4f" % ex["p_value"]
            a(f"- {p_text}, significant at 0.05: {ex['significant']}")
        else:
            a(f"- SRM p = {ex['srm']['p_value']:.2g} at alpha {ex['srm']['alpha']}: "
              "the allocation is wrong, so no p-value or interval is computed")
            a("")
            a(f"**Do not use this allocation.** {ex['note']}")
        a("")
    a("The third scenario is the important one. The treatment rate is higher, and")
    a("a naive readout would call it a win. The allocation is wrong, so the")
    a("comparison is meaningless. The allocation is checked before the outcome")
    a("is computed, so there is no p-value to misquote.")
    a("")
    a("## What the simulation does not cover")
    a("")
    for item in report["limitations"]:
        a(f"- {item}")
    a("")
    a("Real experiments also lose customers to non-compliance, delayed")
    a("conversions and multiple interim looks. The first is handled by")
    a("intention-to-treat analysis, the second by a fixed readout window, and")
    a("the third only by pre-registering a single look.")
    a("")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    report = build()
    os.makedirs(REPORTS, exist_ok=True)

    json_path = os.path.join(REPORTS, "ab_test_simulation.json")
    md_path = os.path.join(REPORTS, "ab_test_simulation.md")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    write_markdown(report, md_path)

    d = report["design"]
    null = report["scenarios"][0]["simulation"]
    designed = report["scenarios"][1]["simulation"]

    print("\n-- A/B framework (SIMULATED EXPERIMENT, not a real campaign) ---")
    print(f"  Pool              : {d['pool_size']} customers, {d['n_per_arm']}/arm")
    print(f"  Required n        : {d['required_n_per_arm']}/arm for +{d['target_lift'] * 100:.1f} pp")
    print(f"  Detectable MDE    : +{d['detectable_mde_at_pool'] * 100:.1f} pp at this pool")
    print(f"  Null false pos.   : {null['rejection_rate'] * 100:.1f}%  "
          f"(coverage {null['ci_coverage'] * 100:.1f}%)")
    print(f"  Designed power    : {designed['rejection_rate'] * 100:.1f}%  "
          f"(coverage {designed['ci_coverage'] * 100:.1f}%)")
    print(f"  SRM 300/141       : p = {report['scenarios'][2]['example']['srm']['p_value']:.2g} "
          f"-> outcome blocked")
    print(f"\n  Wrote {json_path}")
    print(f"  Wrote {md_path}")


if __name__ == "__main__":
    main()
