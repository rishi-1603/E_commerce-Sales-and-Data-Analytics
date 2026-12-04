# Live Demo & Offline Fallback Guide — E-Commerce Analytics
**Primary Live Web App:** https://ecomanalytics-dashboard.vercel.app/  
**API Health Status:** https://ecomanalytics-api.onrender.com/health (same-origin via
`/api/v1/health` on the dashboard host). The Render service is defined in `render.yaml`
but not created yet — both URLs return 404 until it is, and the dashboard then uses its
offline engine.  

---

## 1. What to Do If the Cloud Instance is Sleeping or Cold-Starting
Cloud-hosted serverless containers (e.g., Vercel / Render / Streamlit Community Cloud) may take 10-20 seconds to spin up from an idle state. If reviewing during an interview:

### Option A: Local Instant Execution (Recommended Fallback)
```bash
# Clone and enter directory
git clone https://github.com/rishi-1603/E_commerce-Sales-and-Data-Analytics.git
cd E_commerce-Sales-and-Data-Analytics

# Install requirements
pip install -r requirements.txt

# Launch API server, then open the dashboard in the same browser
uvicorn app.main:app --reload --port 8000
```
Then open `http://localhost:8000/docs` for the API. The deployed dashboard is the copy wired
to an API; opening `dashboard/index.html` from disk has no API behind it and uses the
in-browser engine instead.

### Option B: Quick Smoke-Test (5 Seconds, no browser)
Prove the published figures still match the artifacts they claim to summarise:
```bash
python -m pytest tests/test_claims_registry.py -q
```
`data/claims.json` is the registry a reviewer reads first; this pins every number in it to
its source file.

### Option C: Inspect Verified Static Artifacts
- **Power BI DAX Measures:** See `powerbi/dax_measures.md`
- **Reconciliation Parity Proof:** See `powerbi/reconciliation_matrix.csv`
- **Executive Findings Report:** See `docs/EXECUTIVE_FINDINGS_REPORT.md`
