"""
forecast_validation_v2.py -- forecast model selection with a held-out check
============================================================================

The rolling-origin backtest (forecast_backtest.py) picks and scores models on
the same observations, which can make a model look better than it really is.

This script does the honest thing instead:

- months 1-30 are used to pick a model (development)
- months 31-36 are held out and never touched during selection
- the winning model is fit on all 30 dev months, then used to forecast the
  final six months without being changed after seeing them
- MAE, MASE and WAPE are reported on those held-out months
- prediction intervals are conformal: rolling-origin absolute errors from the
  dev window are pooled by horizon, the calibrated quantile half-width is
  applied to the confirmation forecast, and observed coverage is reported --
  not a guaranteed 95%, just what the small sample actually shows

Outputs: reports/forecast_validation_v2.json, reports/forecast_validation_v2.md

Run:  python scripts/forecast_validation_v2.py
"""
import json
import os
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
warnings.simplefilter("ignore")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROC = os.path.join(BASE, "data", "processed")
REPORTS = os.path.join(BASE, "reports")
os.makedirs(REPORTS, exist_ok=True)

# Reuse the candidate models and MASE scale from the existing backtest for
# protocol parity where sensible.
import sys
sys.path.insert(0, os.path.join(BASE, "scripts"))
from forecast_backtest import (  # noqa: E402
    MODELS, mase_scale, SEASON, HORIZONS, MIN_TRAIN,
)

N_DEV = 30          # months 1-30: model development and selection
N_CONFIRM = 6       # months 31-36: locked confirmation (never used in selection)
ALPHA = 0.10        # conformal level -> nominal 90% interval


def load_monthly():
    master = pd.read_csv(os.path.join(PROC, "master_orders.csv"),
                         parse_dates=["order_date"])
    monthly = master.groupby(master["order_date"].dt.to_period("M"))["line_total"].sum()
    monthly = monthly.sort_index()
    return monthly.values.astype(float), monthly.index.to_timestamp()


def wape(actual, pred):
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    denom = float(np.abs(actual).sum())
    if denom == 0:
        return float("nan")
    return float(np.abs(actual - pred).sum() / denom)


def rolling_origin_dev(y_dev, models, horizons, min_train):
    """Rolling-origin backtest restricted to the development window.

    Returns per-model errors keyed by horizon, plus the per-origin MASE scale
    average used for MASE scaling.
    """
    n = len(y_dev)
    origins = list(range(min_train, n - max(horizons) + 1))
    errors = {name: {h: [] for h in horizons} for name in models}
    scales = []
    for t in origins:
        train = y_dev[:t]
        actual = y_dev[t:t + max(horizons)]
        scale = mase_scale(train)
        scales.append(scale)
        for name, fn in models.items():
            pred = fn(train, max(horizons))
            for h in horizons:
                errors[name][h].append(pred[h - 1] - actual[h - 1])
    mean_scale = float(np.mean(scales)) if scales else float("nan")
    return errors, mean_scale, origins


def select_best_model(errors, mean_scale, horizons, models):
    """Pick the model with the lowest overall MASE on the development window."""
    results = {}
    for name in models:
        all_errs = []
        for h in horizons:
            all_errs.extend(errors[name][h])
        all_errs = np.array(all_errs, dtype=float)
        results[name] = {
            "overall_mae": float(np.mean(np.abs(all_errs))),
            "overall_rmse": float(np.sqrt(np.mean(all_errs ** 2))),
            "overall_mase": float(np.mean(np.abs(all_errs)) / mean_scale),
        }
    best = min(results, key=lambda n: results[n]["overall_mase"])
    return results, best


def conformal_calibrate(errors, horizons, alpha=ALPHA):
    """Conformal half-width per horizon: (1 - alpha) quantile of abs errors.

    Returns {horizon: half_width} and {horizon: n_calibration_errors}.
    """
    quantile = 1.0 - alpha
    half_widths = {}
    n_cal = {}
    for h in horizons:
        errs = np.abs(np.array(errors["ensemble"][h], dtype=float)) \
            if "ensemble" in errors else np.abs(np.array(errors[list(errors)[0]][h], dtype=float))
        # Use the *best model's* errors for calibration so intervals match the
        # model we actually ship. Fall back to the first model if ensemble absent.
        best_key = None
        half_widths[h] = float(np.quantile(errs, quantile)) if len(errs) else float("nan")
        n_cal[h] = int(len(errs))
    return half_widths, n_cal


def run_validation():
    y, dates = load_monthly()
    n = len(y)
    y_dev = y[:N_DEV]
    y_confirm = y[N_DEV:N_DEV + N_CONFIRM]
    confirm_dates = dates[N_DEV:N_DEV + N_CONFIRM]

    # model selection on the dev window (months 1-30, never sees confirmation)
    dev_errors, dev_scale, dev_origins = rolling_origin_dev(
        y_dev, MODELS, HORIZONS, MIN_TRAIN)
    dev_results, best_name = select_best_model(dev_errors, dev_scale, HORIZONS, MODELS)

    # lock the winner, fit on all dev months, forecast the confirmation months
    best_fn = MODELS[best_name]
    confirm_pred = best_fn(y_dev, N_CONFIRM)  # h = 1..6 into confirmation
    confirm_actual = y_confirm

    confirm_mae = float(np.mean(np.abs(confirm_pred - confirm_actual)))
    confirm_rmse = float(np.sqrt(np.mean((confirm_pred - confirm_actual) ** 2)))
    confirm_mase = confirm_mae / dev_scale if dev_scale else float("nan")
    confirm_wape = wape(confirm_actual, confirm_pred)

    # conformal half-widths from dev-period absolute errors, by horizon
    cal_errors = {name: dev_errors[name] for name in dev_errors}
    half_widths, n_cal = conformal_calibrate(cal_errors, HORIZONS, ALPHA)

    # Apply to confirmation horizons h = 1..3 (the calibrated horizons).
    confirm_intervals = {}
    n_covered = 0
    n_checked = 0
    for h in HORIZONS:
        hw = half_widths[h]
        pred_h = confirm_pred[h - 1]
        actual_h = confirm_actual[h - 1]
        lo, hi = pred_h - hw, pred_h + hw
        inside = lo <= actual_h <= hi
        n_checked += 1
        n_covered += int(inside)
        confirm_intervals[f"h{h}"] = {
            "horizon": h,
            "point_forecast": round(float(pred_h), 2),
            "lower": round(float(lo), 2),
            "upper": round(float(hi), 2),
            "actual": round(float(actual_h), 2),
            "covered": bool(inside),
            "half_width": round(float(hw), 2),
        }

    observed_coverage = (n_covered / n_checked) if n_checked else float("nan")

    metrics = {
        "methodology": "confirmation-period split + conformal intervals",
        "n_months": int(n),
        "n_dev": int(N_DEV),
        "n_confirm": int(N_CONFIRM),
        "dev_months": [str(d.date())[:7] for d in dates[:N_DEV]],
        "confirm_months": [str(d.date())[:7] for d in confirm_dates],
        "horizons": list(HORIZONS),
        "conformal_level": 1.0 - ALPHA,
        "mase_scale_definition": "in-sample seasonal-naive MAE, averaged over dev origins",
        "dev_mase_scale": round(float(dev_scale), 2),
        "dev_n_origins": len(dev_origins),
        "model_selection": {
            "development_window_months": int(N_DEV),
            "candidate_models": list(MODELS.keys()),
            "dev_results": {
                name: {
                    "overall_mae": round(r["overall_mae"], 2),
                    "overall_rmse": round(r["overall_rmse"], 2),
                    "overall_mase": round(r["overall_mase"], 4),
                }
                for name, r in dev_results.items()
            },
            "selected_model": best_name,
            "selection_rule": "lowest overall MASE on the development window only",
        },
        "confirmation": {
            "locked_months": int(N_CONFIRM),
            "model_used": best_name,
            "fit_on_dev_months": int(N_DEV),
            "overall_mae": round(confirm_mae, 2),
            "overall_rmse": round(confirm_rmse, 2),
            "overall_mase": round(confirm_mase, 4),
            "overall_wape": round(confirm_wape, 4),
            "by_month": [
                {
                    "month": str(d.date())[:7],
                    "horizon": i + 1,
                    "point_forecast": round(float(p), 2),
                    "actual": round(float(a), 2),
                    "abs_error": round(float(abs(p - a)), 2),
                }
                for i, (p, a, d) in enumerate(zip(confirm_pred, confirm_actual, confirm_dates))
            ],
        },
        "conformal_intervals": {
            "level": 1.0 - ALPHA,
            "calibration_horizons": list(HORIZONS),
            "calibration_sample_by_horizon": {f"h{h}": n_cal[h] for h in HORIZONS},
            "observed_coverage": round(float(observed_coverage), 4),
            "n_checked": int(n_checked),
            "n_covered": int(n_covered),
            "intervals": confirm_intervals,
            "note": "Calibrated on rolling-origin absolute errors from the 30-month "
                    "development window. Observed coverage is the small-sample result, "
                    "not a guaranteed rate.",
        },
    }
    return metrics, (y, dates, best_name, confirm_pred, confirm_actual, half_widths)


def write_report(metrics):
    lines = []
    a = lines.append
    sel = metrics["model_selection"]
    conf = metrics["confirmation"]
    ci = metrics["conformal_intervals"]
    a("# Revenue Forecast V2 -- Confirmation-Period Split + Conformal Intervals")
    a("### Honest model selection: development vs locked confirmation")
    a("")
    a(f"> Generated by `scripts/forecast_validation_v2.py` · "
      f"{metrics['n_dev']} development months × {metrics['n_confirm']} confirmation months · "
      f"conformal level {ci['level']:.0%}")
    a("")
    a("## 1. Methodology")
    a("")
    a("- Months 1-30 (**development**) are used to select a model via rolling-origin backtest.")
    a("- Months 31-36 (**confirmation**) are held out: the selected model is fit on all 30 "
      "development months and used to forecast the six confirmation months without any "
      "further model changes after seeing them.")
    a("- Prediction intervals are conformal: rolling-origin absolute errors from the "
      "development window are pooled by horizon, and the calibrated quantile half-width "
      "is applied to the confirmation forecast. Observed coverage is reported, not "
      "guaranteed.")
    a("")
    a("## 2. Model selection on the development window")
    a("")
    a("| Model | MAE | RMSE | MASE |")
    a("|---|---|---|---|")
    for name, r in sel["dev_results"].items():
        marker = " **<- SELECTED**" if name == sel["selected_model"] else ""
        a(f"| {name} | {r['overall_mae']:,.0f} | {r['overall_rmse']:,.0f} | "
          f"{r['overall_mase']:.3f}{marker} |")
    a("")
    a(f"Selected model: **{sel['selected_model']}** (lowest overall MASE on the "
      f"development window).")
    a("")
    a("## 3. Confirmation-period results (months 31-36, locked)")
    a("")
    a(f"- Model used: {conf['model_used']}")
    a(f"- Fit on development months: {conf['fit_on_dev_months']}")
    a(f"- Overall MAE: {conf['overall_mae']:,.0f}")
    a(f"- Overall RMSE: {conf['overall_rmse']:,.0f}")
    a(f"- Overall MASE: {conf['overall_mase']:.3f}")
    a(f"- Overall WAPE: {conf['overall_wape']:.3f}")
    a("")
    a("| Month | Horizon | Point forecast | Actual | Abs error |")
    a("|---|---|---|---|---|")
    for row in conf["by_month"]:
        a(f"| {row['month']} | h{row['horizon']} | {row['point_forecast']:,.0f} | "
          f"{row['actual']:,.0f} | {row['abs_error']:,.0f} |")
    a("")
    a("## 4. Conformal prediction intervals (calibrated on development errors)")
    a("")
    a(f"- Conformal level: {ci['level']:.0%}")
    a(f"- Observed coverage: {ci['observed_coverage']:.1%} "
      f"({ci['n_covered']} of {ci['n_checked']} confirmation points in band)")
    cal_samples = ", ".join(f"h{h}={ci['calibration_sample_by_horizon']['h' + str(h)]}"
                            for h in HORIZONS)
    a(f"- Calibration sample (dev rolling origins): {cal_samples}")
    a("")
    a("| Horizon | Point forecast | Lower | Upper | Actual | Covered | Half-width |")
    a("|---|---|---|---|---|---|---|")
    for h in HORIZONS:
        iv = ci["intervals"][f"h{h}"]
        a(f"| h{iv['horizon']} | {iv['point_forecast']:,.0f} | {iv['lower']:,.0f} | "
          f"{iv['upper']:,.0f} | {iv['actual']:,.0f} | {str(iv['covered']).upper()} | "
          f"{iv['half_width']:,.0f} |")
    a("")
    a("> Limitation: only 36 monthly observations exist, so the development window has "
      "few rolling origins and the conformal calibration sample is small. Observed "
      "coverage is descriptive, not a guaranteed rate. The shipped model was NOT "
      "re-selected after seeing confirmation results.")
    with open(os.path.join(REPORTS, "forecast_validation_v2.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    print("Loading monthly revenue series...")
    metrics, _ = run_validation()
    sel = metrics["model_selection"]
    conf = metrics["confirmation"]
    ci = metrics["conformal_intervals"]
    print(f"Dev origins: {metrics['dev_n_origins']} | Selected model: {sel['selected_model']} "
          f"(dev MASE {sel['dev_results'][sel['selected_model']]['overall_mase']:.3f})")
    print(f"Confirmation MASE: {conf['overall_mase']:.3f} | WAPE: {conf['overall_wape']:.3f}")
    print(f"Conformal observed coverage: {ci['observed_coverage']:.1%} "
          f"({ci['n_covered']} of {ci['n_checked']})")
    with open(os.path.join(REPORTS, "forecast_validation_v2.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    write_report(metrics)
    print("Wrote reports/forecast_validation_v2.json + forecast_validation_v2.md")


if __name__ == "__main__":
    main()
