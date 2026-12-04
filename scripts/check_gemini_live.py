"""Live check of the Gemini analyst path.

Run with a real key:
    set GEMINI_API_KEY=...   (PowerShell: $env:GEMINI_API_KEY="...")
    python scripts/check_gemini_live.py

Without the key the script prints SKIP and exits 0, so CI can call it safely.
It fails when the provider errors or returns something that does not match the
five-section contract.
"""
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from app.services.analyst_scope import ANSWER_SECTIONS
from app.services.analytics_ai_service import AnalyticsAIService


def main() -> int:
    if not os.getenv("GEMINI_API_KEY"):
        print("SKIP: GEMINI_API_KEY not set; live provider check not run.")
        return 0

    question = "Which category has the weakest gross margin, and what should I check first?"
    started = time.time()
    result = AnalyticsAIService.ask(question)
    elapsed = round(time.time() - started, 1)

    sections = result.get("answer_sections") or {}
    missing = [name for name in ANSWER_SECTIONS if name not in sections]

    print("model: gemini-3.8-flash")
    print(f"llm_status: {result.get('llm_status')}")
    print(f"latency_s: {elapsed}")
    print(f"sections: {list(sections)}")

    if result.get("llm_status") != "ok":
        print("FAIL: the provider did not return a valid five-section answer.")
        return 1
    if missing:
        print(f"FAIL: missing sections {missing}")
        return 1

    print("PASS: live provider returned the five-section contract.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
