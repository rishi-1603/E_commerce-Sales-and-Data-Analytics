# Commerce Intelligence API Documentation
**Framework:** FastAPI & Uvicorn  
**Base URL:** `http://localhost:8000` (local or Docker; the Vercel deployment is the static dashboard)

All endpoints are versioned under `/api/v1`.

---

## 1. Analytics Endpoints (`/api/v1/analytics`)
- `GET /api/v1/analytics/overview`: Retrieves executive headline metrics (Total Revenue, AOV, Gross Margin %, Orders, Active Customers) with optional `start_date`/`end_date` filters.
- `GET /api/v1/analytics/top-products`: Returns top-performing products ranked by total revenue, including profit margins (optional `limit` param, max 50).
- `GET /api/v1/analytics/trends`: Returns monthly revenue, order volume, and average order value trends.

## 2. Resource Endpoints (`/api/v1`)
- `GET /api/v1/orders`: List orders with pagination and optional `status` filter.
- `GET /api/v1/orders/{order_id}`: Retrieve a single order by ID.
- `POST /api/v1/orders`: Create a new order (idempotent via `Idempotency-Key` header).
- `GET /api/v1/products`: List all products.
- `GET /api/v1/products/{product_id}`: Retrieve a single product by ID.
- `GET /api/v1/customers`: List all customers.
- `GET /api/v1/customers/{customer_id}`: Retrieve a single customer by ID.
- `GET /api/v1/health`: Health check with database connectivity verification.

## 3. Natural Language to SQL Copilot (`/api/v1/query`)
- `POST /api/v1/query/nl-to-sql`:
  - **Input:** JSON payload `{"question": "What is total revenue?"}`
  - **Supported scope:** total revenue, profit and margin; revenue and margin by category; revenue by region; top products by revenue; average order value; order and customer counts; cancellations; order-status distribution.
  - **Refusal:** a question outside that scope returns `generated_sql: ""`, `row_count: 0`, `data: []` and an explanation beginning `Refused:`. No SQL is generated or executed.
  - **Security & Guardrails:** read-only SELECT only, sqlglot AST validation, whitelisted analytical tables, and `LIMIT` capped at 100.
  - **Tests:** `tests/api/test_nl_query_accuracy.py` pins the aggregate definitions and refusal behavior; `tests/api/test_security_nl_query.py` pins the AST guard.

The 100% execution-accuracy figure belongs to the evaluated engine in `scripts/nl_to_sql.py`
(37/37 on the 37-question benchmark, 100% refusal correctness, 0 fabricated answers). It is not a
claim about this endpoint, which uses a separate deterministic intent router.

## 4. AI Analyst (`/api/v1/ai/ai-analyst`)

`POST /api/v1/ai/ai-analyst` with `{"question": "..."}` (3–500 characters).

Python owns the numbers and two decisions; Gemini only writes prose.

| Stage | Behaviour |
|---|---|
| Scope & refusal | Questions asking for net profit/net income, marketing or ad spend, CAC/ROAS, competitor or market-share data, website traffic/sessions/conversion, campaign results, or inventory movement are refused before any model call. |
| Calculation | `AnalyticsAIService.perform_full_analysis` computes KPIs from `data/processed/*.csv`. The prompt carries only the blocks the question needs (revenue, products, customers, operations, forecast, or the full overview). |
| Answer contract | Exactly five labelled sections in order: `Direct answer`, `Evidence`, `Interpretation`, `Limits`, `Next action`. A missing, duplicated, out-of-order or empty section rejects the reply; a short `Limits` body such as `None.` is accepted. `Evidence` is then overwritten with the computed figures, so the model cannot put an invented number there. |
| Fallback | A rejected reply or provider error is replaced by a deterministic answer built from the same computed figures. `llm_status` says which path ran. |

Response fields: `question`, `analysis`, `gemini_response` (the rendered five sections),
`answer_sections` (the five parts as an object), `refused`, `scope`, `llm_status`
(`ok` / `fallback` / `refused`), `generated_at`, `disclaimer`.

Status codes: `200` for an answer or a refusal (a refusal is a valid answer, not an error);
`503` when `GEMINI_API_KEY` is not configured on the server; `400` for an invalid request;
`500` for an unexpected failure. The key is read from the server environment and never
appears in a response.

Tests: `tests/test_ai_analyst_contract.py` (refusal gate, prompt scoping, section
parsing, fallback, dashboard wiring) and `tests/test_analytics_ai_service.py` (existing
service and endpoint coverage). `scripts/check_gemini_live.py` exercises the real provider
when a key is present.

Deployment status: the endpoint, `render.yaml` and the `vercel.json` rewrite are
committed and tested locally. The Render service has not been created yet, so the
public host returns 404 and the deployed dashboard falls back to its client-side
engine. Once the Blueprint is applied and `GEMINI_API_KEY` is set on Render, the
same route serves live answers with no key in the browser.
