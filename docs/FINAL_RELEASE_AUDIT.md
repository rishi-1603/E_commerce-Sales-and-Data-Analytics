# Publication verification — E-Commerce Sales & Customer Analytics

> **Dated snapshot (2026-10-30).** Test counts below describe that release.
> Current suite: **383 tests** (`docs/TEST_REPORT.md`).

Audit date: 2026-10-30. This follow-up supersedes the earlier snapshot that treated PostgreSQL, fresh screenshots and accessibility tooling as wholly unperformed.

## What was executed

- Fresh-source branch with recoverable commits; no unrelated changes overwritten.
- Independent raw-data calculations and actual PostgreSQL execution, with dialect boundaries documented.
- Actual anonymous browser rendering, tab/navigation actions, representative filters, downloads and deterministic assistant workflows.
- Fresh screenshots stored in `docs/screenshots/web_*.png` (all 12 web-dashboard pages, captured from the live Vercel deployment in November 2026) and referenced by the README.
- axe-core WCAG 2 A/AA and 2.1 AA checks at desktop/mobile, with measured defects repaired. Automated scans do not certify screen-reader usability.
- Direct deterministic AI benchmark execution, selected static checks and full regression: **197 tests**.
- Reviewed integration of the related publication-audit PR. The unrelated E-Commerce revenue PR remains outside this release.

## Evidence by area

| Area | Result and boundary |
|---|---|
| Structure/documentation | PASS for corrected links, fresh screenshot references and this separated audit set |
| Metrics/data quality | PASS for independently recomputed figures in [data validation](DATA_AND_METRIC_VALIDATION.md); not every future metric |
| SQL | PASS: all original PostgreSQL scripts executed |
| Code/static checks | PASS for Ruff E9/F63/F7/F82/F401/F541/F841; not an exhaustive proof of correctness |
| Regression | 197 tests pass; tests not weakened or skipped |
| Functionality | Representative workflows recorded in [feature matrix](FEATURE_VERIFICATION_MATRIX.md); combinatorial coverage remains partial |
| Accessibility | Automated tested scope repaired; incomplete axe checks and manual assistive-technology review remain PARTIAL |
| Security | [Security scope](SECURITY_AUDIT.md); no blanket security certification |
| Performance | Bounded local API concurrency and warm browser checks, not production capacity/stress certification |
| CI/release | Exact published commit and its Actions result must be checked at [GitHub Actions](https://github.com/rishi-1603/E_commerce-Sales-and-Data-Analytics/actions) |
| Deployment identity | Changed behavior checked separately; no whole-commit Streamlit attestation without platform build metadata |

## Documents

[Issues](ISSUE_REGISTER.md) · [Data/SQL/statistics](DATA_AND_METRIC_VALIDATION.md) · [Features](FEATURE_VERIFICATION_MATRIX.md) · [Security](SECURITY_AUDIT.md) · [Release checklist](RELEASE_CHECKLIST.md)

## Verdict

**READY WITH DISCLOSED LIMITATIONS for the checked portfolio-demonstration scope**, contingent on the final pushed commit passing CI. Not a claim of clinical validity, real fraud detection, realized savings, exhaustive accessibility, or production-scale reliability.

## Recruiter notes

### 15-second summary
Commercial analytics case study linking sales, customer retention and pricing questions to reproducible SQL/Python outputs and a dashboard.

### One-minute technical overview
Commercial analytics case study linking sales, customer retention and pricing questions to reproducible SQL/Python outputs and a dashboard. The workflow defines entities and denominators, validates selected calculations independently, and presents findings with reproducible Python/SQL evidence. Statistical results are framed as descriptive or scenario-based where causal evidence is absent. Review the limitations before interpreting any model, risk score or financial estimate. Tests support reproducibility but do not prove production performance.

### Three analytical achievements
- Revenue and margin use explicit order-status and line-item definitions; tests reconcile analytical outputs.
- Discount scenarios quantify required volume lift rather than claiming causal promotion impact.
- Forecast challengers are compared with shared rolling-origin baselines; losing models remain documented.

### Three technical challenges
- Maintaining four identical deployment HTML copies.
- Avoiding leakage and denominator drift in retention/churn metrics.
- Distinguishing modeled campaign economics from measured uplift.

### Five interview questions
- Which order statuses count as revenue, and why?
- What is the difference between an order and a line item?
- Why can observational discounts not establish demand elasticity?
- How is the forecast baseline evaluated?
- What would validate a win-back campaign in practice?

## Extended accessibility follow-up — 2026-10-31

All main pages/tabs were keyboard-activated and scanned after animations settled. The extended scan found additional contrast defects beyond the earlier default-page scan. E-Commerce retention heatmap text now uses contrast-based black/white selection on solid computed backgrounds; HealthGuard native theme settings now match the existing dark CSS so widget labels remain readable. This expands automated coverage but does not certify real screen-reader use or every possible UI state.

## Language and claim-scope review — 2026-10-31

Rewrote the executive brief around measured dataset findings and conditional decisions. Removed unsupported production-readiness, customer-acquisition-cost and guaranteed-future-performance claims; corrected stale interview-note counts and bounded the testing claims.

Numerical findings were not increased or relabelled as real-world outcomes. Synthetic-data, AI-use, evaluation-scope and deployment limitations remain explicit.
