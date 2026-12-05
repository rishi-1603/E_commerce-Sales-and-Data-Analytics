# DEPLOYMENT VERIFICATION — E-Commerce
### Verified 2026-10-18

> **Dated verification log.** Test counts below are the counts at each check date.
> Current suite: **383 tests** (`docs/TEST_REPORT.md`).

## Targets
| Component | Where | URL |
|---|---|---|
| Dashboard (static HTML/Chart.js) | Vercel | https://ecomanalytics-dashboard.vercel.app/ |
| Repository + CI | GitHub Actions | rishi-1603/E_commerce-Sales-and-Data-Analytics |

## Machine-verified (2026-10-18)
- HTTP check on the dashboard URL: **200 OK**.
- CI latest run: **success** (pipeline -> eval scripts -> pytest, 196 tests).
- Regeneration chain: metrics artifacts rebuild from scripts on every CI run.

## Manual checks the owner should do before sharing the link (click-through)
1. Open all 6 dashboard pages; spot-check one number per page against reports/.
2. Confirm charts render on mobile width.
3. Re-run `python run_pipeline.py && python -m pytest tests/` locally after any change.

## Redeployment
Vercel redeploys on push to main (static build). No secrets or env vars required
for the dashboard itself.

## Rollback
Git revert on main -> Vercel rebuilds previous state. Dashboard reads precomputed
JSON, so a broken pipeline cannot corrupt an already-deployed page.

---

# Fresh verification — 2026-11-17 (full browser session)

Supersedes the 2026-10-18 HTTP-200-only check above. Independent audit pass
(documented in `docs/PORTFOLIO_FINAL_AUDIT_2026-11-17.md`).

## Machine-verified (2026-11-17, real Chromium against the live URL)

> Snapshot: the 448 cooling-off figure below predates the 2026-11-18 churn
> redefinition (current value: 441). The browser check verifies layout and
> availability, not the current KPI values.
- Page loads, title "EcomAnalytics — E-Commerce Sales & Customer Intelligence".
- **Console: 0 errors, 0 warnings.** Network: 10 requests, 0 failed / 4xx / 5xx.
- Hero KPIs match canonical: ₹5.93 Cr revenue · ₹3.20 Cr profit · 54.0% margin ·
  9,933 orders · 1,991 customers · ₹5,968 AOV · 448 cooling-off · return rate 10.2%
  (1,223 of 12,000 placed).
- Navigation: all 12 page sections present; Sales Performance activates and renders
  9,312 Delivered · 77.6%, 844 Cancellations · 7.0%, best category Sports and top
  region West (both match `reports/fact_sheet.json`).
- Responsive: viewport meta present; `@media` rules for hamburger (≤900px), KPI
  grid collapse (≤1080/560px), `prefers-reduced-motion`.
- Genuine screenshot: `docs/screenshots/live_deployment_2026-11-17.png`.
- CI green on audited commit `a8bf7e9` (run #88, plus Pages deploy success).

## Limitation of this check
Viewport-resize was unavailable in the audit browser, so no rendered ~390px
screenshot; responsiveness was verified via live-CSS inspection. Audit-harness
synthetic clicks did not trigger inline `onclick` handlers; navigation was verified
by executing the page's own `nav()` handler in the live DOM (environment
observation, not a product defect).

---

# Day 5 — API deployment to Render

**Prepared 2026-12-04. Service creation is the owner's step; nothing here was marked
verified until it had been run.**

## What is in the repo

| File | Purpose |
|---|---|
| `render.yaml` | Render Blueprint: Python web service `ecomanalytics-api`, `pip install -r requirements.txt`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`, `GEMINI_API_KEY` declared `sync: false` so Render prompts for it and never reads it from Git |
| `vercel.json` | Rewrites `/api/:path*` to `https://ecomanalytics-api.onrender.com/api/:path*`, keeping the browser on one origin so no key and no CORS preflight cross the wire |
| `app/core/config.py` | `ALLOWED_ORIGINS` includes both canonical Vercel domains, for direct calls that bypass the rewrite |
| `scripts/check_gemini_live.py` | Real-provider check; prints `SKIP` and exits 0 without a key |
| `index.html` (+ 3 copies) | Chat calls `/api/v1/ai/ai-analyst` with a 20 s abort, then falls back to the offline engine |

## Owner steps (one time)

1. Render dashboard → **New → Blueprint** → point at this repository. Render reads
   `render.yaml`.
2. When prompted, paste the Gemini key into `GEMINI_API_KEY`. Render stores it as a
   secret; it is not in the repo, not in Vercel, and never sent to the browser.
3. Confirm the assigned hostname. `render.yaml` names the service
   `ecomanalytics-api`, so Render normally assigns `https://ecomanalytics-api.onrender.com`.
   **If that name was taken, the real URL differs** — update the `destination` in
   `vercel.json` to match before redeploying Vercel.
4. Let the first deploy pass its health check (`/health` queries the SQLite DB).

## Verification, in order

```bash
# 1. Render is alive and its DB answers
curl -s https://ecomanalytics-api.onrender.com/health

# 2. The Vercel rewrite reaches Render
curl -s https://ecomanalytics-dashboard.vercel.app/api/v1/health

# 3. A supported question returns five sections
curl -s -X POST https://ecomanalytics-dashboard.vercel.app/api/v1/ai/ai-analyst \
  -H "Content-Type: application/json" \
  -d '{"question":"Which category has the weakest gross margin?"}'

# 4. An absent field is refused with HTTP 200 and no model spend
curl -s -X POST https://ecomanalytics-dashboard.vercel.app/api/v1/ai/ai-analyst \
  -H "Content-Type: application/json" \
  -d '{"question":"What is my net profit?"}'
```

A correct step 4 returns `"refused": true`, `"llm_status": "refused"`, and a
`Direct answer` naming the missing cost lines. Step 3 returns `"llm_status": "ok"` when
the provider is healthy and `"fallback"` with computed figures when it is not — both are
valid answers, and the second is never an error string.

## Known states

- **Before the Render service exists**, step 2 returns a 502 and the dashboard quietly
  uses the offline engine. That is the designed fallback, not a broken page.
- **Render free tier sleeps** after idle time; the first request after a sleep can take
  10–30 s. The client aborts at 20 s and falls back, so the UI never hangs. The message
  then says `Offline engine`, which is accurate.
- A successful real-provider run still needs recording once the key is configured:
  `python scripts/check_gemini_live.py` should print `PASS`.
