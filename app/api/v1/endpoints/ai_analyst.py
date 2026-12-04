"""
AI Analyst endpoint — grounded, scoped, and allowed to refuse.
=============================================================
Scope and refusal happen in Python, KPIs are computed there, Gemini only writes
the five-section explanation, and a contract violation falls back to computed text.
"""
import logging
import time
from collections import deque
from typing import Deque, Optional

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool

from app.schemas.query import AIAnalystRequest, AIAnalystResponse
from app.services.analytics_ai_service import AnalyticsAIService

logger = logging.getLogger(__name__)

router = APIRouter()

# Per-process request budget. Each Render worker keeps its own counter; the free
# tier runs one. This is a quota guard against reload loops, not authentication.
_WINDOW_S = 60
_LIMIT = 30
_hits: Deque[float] = deque()


def _rate_limited(now: Optional[float] = None) -> bool:
    current = time.monotonic() if now is None else now
    while _hits and current - _hits[0] > _WINDOW_S:
        _hits.popleft()
    if len(_hits) >= _LIMIT:
        return True
    _hits.append(current)
    return False


@router.post("/ai-analyst", response_model=AIAnalystResponse, tags=["AI Analyst"])
async def ask_ai_analyst(request: AIAnalystRequest):
    """
    EcomAI Business Analyst: ask any business question.

    Architecture:
    1. Python checks whether the dataset can answer the question at all and
       refuses absent fields (net profit, ad spend, CAC, competitors, traffic,
       campaign results, inventory) before any model call.
    2. Pandas calculates verified KPIs from data/processed/*.csv, scoped to the
       metric family the question touches.
    3. Gemini writes a five-section answer (direct answer, evidence,
       interpretation, limits, next action); Python validates the sections,
       replaces Evidence with computed figures, and falls back to a
       deterministic answer when the reply is unusable.

    The LLM NEVER calculates - it only interprets verified Python results.
    All numbers come from the dataset, respecting metric definitions in data/metrics.json.
    """
    if _rate_limited():
        raise HTTPException(
            status_code=429,
            detail="Too many analyst requests; retry in a minute.",
        )
    try:
        # pandas and the provider call are blocking; keep them off the event loop.
        result = await run_in_threadpool(AnalyticsAIService.ask, request.question)
        return AIAnalystResponse(**result)
    except ValueError as e:
        if "GEMINI_API_KEY" in str(e):
            raise HTTPException(
                status_code=503,
                detail="AI Analyst unavailable: GEMINI_API_KEY not configured on server"
            )
        logger.warning("AI analyst validation error: %s", e)
        raise HTTPException(status_code=400, detail="Invalid request.")
    except Exception:
        logger.exception("AI analyst failed")
        raise HTTPException(status_code=500, detail="Analysis failed.")