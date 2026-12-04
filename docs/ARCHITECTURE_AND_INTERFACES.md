# ARCHITECTURE & INTERFACES — E-Commerce

> Two database engines, one schema. PostgreSQL is the analytics target for the SQL
> portfolio; SQLite is the zero-config runtime for the FastAPI app. They are never
> mixed in one query path.

## 1. Data flow

```
data/raw/*.csv  (seeded generator: 12,000 orders / 25,384 lines / 2,000 customers / 150 products)
   │
   ├─> run_pipeline.py  (8 steps, timestamped log)
   │      ├─> data/processed/*.csv        cleaned frames + master_orders (Delivered + Processing)
   │      ├─> data/metrics.json           semantic layer: every headline KPI + caveat
   │      ├─> reports/*.json / *.md       churn, forecast, discount, win-back, CLV, RFM evidence
   │      ├─> docs/figures/*.png          static analysis charts
   │      └─> decision_layer.json         dashboard feed
   │
   ├─> sql/01..12  (PostgreSQL 14+)       schema, cleaning, 10 analysis scripts
   │
   └─> data/ecommerce.db  (SQLite)        auto-created and seeded by app/db/session.py
          └─> app/ (FastAPI)              REST endpoints + grounded NL-to-SQL assistant

dashboard/dashboard.html  (canonical Chart.js source)
   └─> scripts/inject_pricing_dashboard.py  injects pricing/win-back pages, syncs 4 copies
          └─> Vercel static deploy
```

## 2. Module interfaces (contract level)

| Module | Input | Output | Contract |
|---|---|---|---|
| `run_pipeline.py` | raw CSVs | processed CSVs, figures | exits non-zero on any step failure; logs to `pipeline.log` (metrics JSON is written by the evaluation scripts, not this pipeline) |
| `python/eda/01_eda_preprocessing.py` | raw CSVs | `master_orders.csv` | revenue population = Delivered + Processing only |
| `python/segmentation/02_rfm_segmentation.py` | `master_orders.csv` | RFM segments, cluster labels | 5-quantile scoring; 8 named segments; sizes sum to 1,991 |
| `python/churn/03_churn_analysis.py` | `master_orders.csv` | churn scores, features, gains chart | features strictly pre-cutoff; label is the 180-day post-cutoff window |
| `python/forecasting/04_revenue_forecasting.py` | monthly revenue series | forecast + bootstrap band | band is indicative: empirical coverage 9.5% |
| `python/eda/05_product_profitability.py` | `master_orders.csv` | BCG proxy buckets | median units vs median margin, not market share/growth |
| `python/stats/06_statistical_analysis.py` | `master_orders.csv` | test results | effect sizes reported with p-values |
| `python/clv/07_customer_lifetime_value.py` | `master_orders.csv` | historical + predictive CLV | top decile ≈ 42% of projected CLV |
| `scripts/churn_calibration.py` | `master_orders.csv` | `churn_calibration_metrics.json` + report + figure | 64/16/20 fit/cal/cal-test split; isotonic is the shipped calibrator |
| `scripts/forecast_backtest.py` | monthly revenue series | `forecast_backtest.md` + metrics | 10 origins × 3 horizons; MASE vs drift and seasonal-naive |
| `scripts/forecast_validation_v2.py` | monthly revenue series | `forecast_validation_v2.json` + summary block | 30-month dev / 6-month locked confirmation; intervals are conformal by horizon |
| `python/operations/order_health_analysis.py` | raw `orders.csv` + `order_items.csv` | `order_health_analysis.json` + report | returns measured at order grain; shipping never summed after a line-item join |
| `python/experiments/ab_test.py` | design inputs (baseline, lift, pool) | `ab_test_simulation.json` + report | customer-level unit; Newcombe interval; SRM blocks the readout; every figure labelled simulated |
| `scripts/sql_python_parity.py` | `data/raw/*.csv` + live PostgreSQL | `reports/sql_python_parity.json` (CI-generated, not committed) | 17 checks; counts exact, money within 0.01 INR; runs against `postgres:17` after every SQL script |
| `scripts/nl_to_sql.py` | natural-language question | SQL + result, or refusal | read-only SQL; refuses unanswerable questions |
| `evals/run_eval.py` | 37-question benchmark | `results_fallback.json` | gate: accuracy ≥ 0.90, refusals counted, fabricated numbers counted |
| `scripts/inject_pricing_dashboard.py` | `dashboard/dashboard.html` + reports | 4 byte-identical dashboard copies | SHA256 equality enforced by tests |

## 3. Two databases, on purpose

| | PostgreSQL (`sql/`) | SQLite (`data/ecommerce.db`) |
|---|---|---|
| Role | Analytics warehouse: schema + 12 scripts (cleaning, KPIs, 10 analyses) a reviewer can run | Application runtime for the FastAPI demo |
| Setup | `psql -f sql/01_database_schema.sql`, then `\COPY` from `data/raw/` | auto-created and seeded on first app start |
| Grain | `orders` = order header, `order_items` = product line | same four tables, same grain |
| Why | Window functions, CTEs, `FILTER`, date math — the SQL skills being demonstrated | zero-config: `uvicorn app.main:app` works on a clean checkout |
| Config | not wired into the Python pipeline | `DATABASE_URL` / `SYNC_DATABASE_URL` in `app/core/config.py` |

CI runs the SQL, it does not merely read it. A `postgres:17` service is started,
the four raw CSVs are loaded in foreign-key order, and every script in `sql/` is
executed with `ON_ERROR_STOP=1`; `scripts/sql_python_parity.py` then recomputes
17 figures in pandas and fails the job when a count differs or money drifts past
0.01 INR. The parity report is engine-specific and regenerated per run, so it is
printed, not committed.

## 4. Deployment targets

- **Dashboard:** static HTML/Chart.js on Vercel — https://ecomanalytics-dashboard.vercel.app/
  and https://ecom-zeta-one.vercel.app/ (four byte-identical copies in the repo; Vercel
  serves the root `index.html`).
- **API:** FastAPI + SQLAlchemy async; the Render deployment lives in `render.yaml`
  (health check `/health`, SQLite runtime). The Gemini key is a Render dashboard secret;
  it is never in the repo and never in the browser. Vercel rewrites `/api/*` to the Render
  URL, so the dashboard calls a same-origin path; until the Render service exists the
  rewrite 502s and the dashboard silently uses its offline engine.
  Locally: `uvicorn app.main:app --reload`.
- **AI analyst:** request goes to `/api/v1/ai/ai-analyst` → Python refuses absent-field
  questions, computes the scoped metric family, then Gemini writes five labelled
  sections; a contract violation or provider error is replaced by a deterministic
  Python answer. If the API is unreachable the dashboard falls back to its offline engine.
- **Power BI:** `.pbix` compiled with embedded data (opens without refresh) and `.pbip`
  editable source (needs "Refresh now"). Separate artifact from the web dashboard.
- **CI:** GitHub Actions (Python 3.11): flake8 → generate → pipeline → calibration/backtest →
  pricing/win-back/eval/challenger/inject → init DB → pytest (383) → SQL/Python parity
  against a live `postgres:17`.

## 5. Design rules

- **Precompute, don't serve a model.** The dashboard reads pinned JSON. There is no live
  inference endpoint, which is honest for a portfolio product and keeps the demo free.
- **Evaluation scripts run before tests in CI**, so pinned metrics are always regenerated
  from code, never hand-edited.
- **One semantic layer.** `data/metrics.json` is the single source of truth; the README,
  dashboard, and tests all quote it.
- **Fail closed.** The NL-to-SQL assistant refuses unanswerable questions rather than
  inventing a query; the eval gate counts fabrications.
