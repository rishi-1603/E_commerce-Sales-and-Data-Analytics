# Deployment Notes — E-Commerce Sales & Data Analytics

> **Status**: Core CI ✅ green • Dashboard **LIVE** • API Render service **pending**

---

## What Works (Verified in CI)

| Component | Status | Evidence |
|-----------|--------|----------|
| **API (FastAPI)** | ✅ Builds & runs | `API smoke test` step in CI: imports app, hits `/health`, SQLite connected |
| **Dashboard (Chart.js)** | ✅ Syntax valid | `node --check` on all JS; HTML served by Vercel config |
| **SQL Analytics** | ✅ Parity verified | `sql-parity` job: PostgreSQL 17 + pandas agree to 0.01 INR |
| **Data Pipeline** | ✅ Reproducible | `Generate data → Run pipeline → Evaluation` all pass |
| **Power BI Report (.pbir)** | ✅ Builds clean | 4 pages, 44 files, `py_compile` passes, `definition.pbir` created |
| **Tests** | ✅ 383 passed | Full pytest suite + claims registry pins |
| **Lint** | ✅ Clean | flake8 with project ignore list exits 0 |

---

## What Needs Owner Action (External Dependencies)

| Service | Config Present? | What Owner Must Do | Blocked? |
|---------|-----------------|-------------------|----------|
| **Render (API)** | `render.yaml` ✅ | Create `ecomanalytics-api` web service in Render dashboard; add `GEMINI_API_KEY` as secret | **PENDING** — service not created; `https://ecomanalytics-api.onrender.com/health` returns 404 |
| **Vercel (Dashboard)** | `vercel.json` ✅ | **LIVE** at `https://ecomanalytics-dashboard.vercel.app/` | ✅ Verified 200 OK |
| **Power BI Service** | `.pbir` builds ✅ | Open `powerbi/pbix/EcomAnalytics.Report/definition.pbir` in Power BI Desktop → Publish to workspace | Cloud publish & scheduled refresh unverified |
| **CodeRabbit Reviews** | Config exists | Run `coderabbit auth login` once (CLI currently signed out) | PR reviews unavailable until auth |
| **GitHub PATs** | — | Two PATs pasted in chat history — **rotate immediately** | Security risk |

---

## Local Development

```bash
# API (SQLite, zero-config)
cd C:\path\to\ecom
uvicorn app.main:app --reload --port 8000
# Health: http://localhost:8000/health
# Docs:   http://localhost:8000/docs  (dev only)

# Dashboard (static)
cd dashboard
python -m http.server 8080
# Open http://localhost:8080

# Full pipeline
python data/raw/generate_data.py
python run_pipeline.py
python -m pytest tests/ -v

# Power BI report build
python powerbi/pbix/build_report_pbir.py
# Output: powerbi/pbix/EcomAnalytics.Report/definition.pbir
```

---

## Environment Variables

| Variable | Required? | Where | Notes |
|----------|-----------|-------|-------|
| `GEMINI_API_KEY` | Yes (AI Analyst) | Render dashboard / local `.env` | Never commit |
| `SECRET_KEY` | Auto-generated if missing | `.env` / Render | `secrets.token_urlsafe(48)` fallback |
| `DATABASE_URL` | Auto (SQLite default) | `.env` / Render | Override for Postgres |
| `API_KEY` | Optional | `.env` / Render | Enables `/api/` gate when set |

---

## CI Workflow (`.github/workflows/ci.yml`)

```
test (ubuntu-latest, Python 3.11)
 ├─ Lint (flake8)
 ├─ Generate synthetic data
 ├─ Run pipeline + evaluation modules
 ├─ Validate dashboard JS (node --check)
 ├─ Initialize DB schema
 ├─ API smoke test (import + /health with SQLite)  ← NEW
 ├─ Full test suite (383 tests, claims pins)
 └─ sql-parity (PostgreSQL 17)
      ├─ Create schema (12 SQL scripts)
      ├─ Load CSVs
      ├─ Run all analysis scripts
      └─ Compare SQL vs pandas (±0.01 INR)
```

---

## Known Limitations (Honest Disclosure)

1. **No live Render service** — CI validates the app starts; the public URL is a config placeholder.
2. **Power BI Service publish untested** — `.pbir` builds and passes schema checks; publishing requires Power BI Desktop + Pro license.
3. **dbt environment removed** — The 7-day upgrade plan was reverted; local dbt rerun needs rebuild.
4. **CodeRabbit unsigned** — Owner must run interactive login.
5. **Two GitHub PATs exposed in chat** — Rotate at github.com/settings/tokens.

---

## Verification Checklist for Owner

- [ ] Rotate GitHub PATs (Settings → Developer settings → Personal access tokens)
- [ ] `coderabbit auth login` (interactive)
- [ ] Create Render web service `ecomanalytics-api` from `render.yaml`
- [ ] Add `GEMINI_API_KEY` to Render service environment
- [x] **DONE** — Connect repo to Vercel → `https://ecomanalytics-dashboard.vercel.app/` (verified 200)
- [ ] Open `powerbi/pbix/EcomAnalytics.Report/definition.pbir` in Power BI Desktop → Publish
- [ ] Create Render web service `ecomanalytics-api` from `render.yaml`
- [ ] Add `GEMINI_API_KEY` to Render service environment
- [ ] Verify `https://ecomanalytics-api.onrender.com/health` returns `{"status":"ok","database":"connected"}`

---

*Generated as part of audit closure. All CI-verified items are evidence-backed; external items are explicitly flagged.*