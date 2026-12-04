"""Contract tests for the AI analyst scope, refusal gate and section parsing.

These cover the parts that must be deterministic: what the analyst refuses,
which prompt blocks a question receives, and what happens when the model
returns something that does not match the five-section contract.
"""
import os
import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from app.services.analyst_scope import (
    ANSWER_SECTIONS,
    parse_sections,
    scope_question,
)
from app.services.analytics_ai_service import AnalyticsAIService


VALID_REPLY = """Direct answer
Sports leads on gross profit, and Beauty carries the thinnest margin.

Evidence
Revenue is 59,283,619.32 across 9,933 delivered or processing orders. Gross margin is 54.0%.

Interpretation
The gap is large enough that a pricing review in Beauty would move the blended margin.

Limits
Figures come from the synthetic seeded dataset. Gross profit is not net profit.

Next action
Check discount depth on the five largest Beauty SKUs before changing any list price."""


def _client_returning(text):
    client = MagicMock()
    response = MagicMock()
    response.text = text
    client.models.generate_content.return_value = response
    return client


class TestRefusalGate:
    @pytest.mark.parametrize("question,topic", [
        ("What is my net profit?", "net profit"),
        ("Show me the bottom line after tax", "net profit"),
        ("What is my customer acquisition cost?", "marketing efficiency"),
        ("What ROAS did we get last month?", "marketing efficiency"),
        ("How do we compare to competitors?", "competitors"),
        ("What is our market share?", "competitors"),
        ("What is the website conversion rate?", "storefront traffic"),
        ("How much traffic did we get?", "storefront traffic"),
        ("Show inventory turnover by category", "inventory"),
        ("What were the win-back campaign results?", "campaign results"),
        ("What were the results of the win-back campaign?", "campaign results"),
        ("How did the win-back campaign perform?", "campaign results"),
        ("How did the campaign go?", "campaign results"),
        ("What did the email campaign earn?", "campaign results"),
    ])
    def test_absent_fields_are_refused(self, question, topic):
        scope = scope_question(question)
        assert scope.refusal is not None, question
        assert scope.refusal.topic == topic

    @pytest.mark.parametrize("question", [
        "What is my gross profit?",
        "Which category has the weakest margin?",
        "Analyze customer retention",
        "How is revenue trending?",
        "What is the order funnel?",
        "Forecast next quarter",
        # Ordinary analyst phrasing, not a request for net profit.
        "What is the take-home message from this analysis?",
        "Give me the bottom line on revenue this quarter.",
        "What is the gross profit after cost of goods?",
        # The order funnel is supported even though the word appears.
        "What is the order conversion rate?",
        # Substitute products are answerable from the basket data.
        "Which products are rivals to each other?",
    ])
    def test_supported_questions_pass_the_gate(self, question):
        assert scope_question(question).refusal is None

    def test_refusal_does_not_call_the_model(self):
        with patch.object(
            AnalyticsAIService, "_get_gemini", side_effect=AssertionError("model was called")
        ):
            result = AnalyticsAIService.ask("What is my net profit?")

        assert result["refused"] is True
        assert result["llm_status"] == "refused"
        assert tuple(result["answer_sections"]) == ANSWER_SECTIONS

    def test_refusal_answer_names_the_missing_field(self):
        result = AnalyticsAIService.ask("What is my net profit?")
        answer = result["answer_sections"]["Direct answer"]
        assert "operating expenses" in answer
        assert "net profit" in result["answer_sections"]["Next action"].lower()


@pytest.fixture(scope="module")
def analysis():
    return AnalyticsAIService.perform_full_analysis("scope fixture")


class TestPromptScope:
    def _prompt(self, analysis, question):
        scope = scope_question(question)
        assert scope.refusal is None
        _, user_prompt = AnalyticsAIService._build_gemini_prompt(analysis, scope)
        return user_prompt

    def test_product_question_omits_customer_block(self, analysis):
        prompt = self._prompt(analysis, "Which category has the weakest margin?")
        assert '"top_products"' in prompt
        assert '"customer_analysis"' not in prompt

    def test_customer_question_omits_product_block(self, analysis):
        prompt = self._prompt(analysis, "Analyze customer retention")
        assert '"customer_analysis"' in prompt
        assert '"top_products"' not in prompt

    def test_revenue_question_includes_monthly_series(self, analysis):
        prompt = self._prompt(analysis, "How is revenue trending?")
        assert '"monthly_revenue"' in prompt
        assert '"operations"' not in prompt

    def test_forecast_question_includes_forecast_block(self, analysis):
        prompt = self._prompt(analysis, "Forecast next quarter")
        assert '"forecast"' in prompt
        assert "Historical backtest" in prompt

    def test_broad_question_keeps_the_full_picture(self, analysis):
        prompt = self._prompt(analysis, "What are my biggest business risks?")
        for block in ("monthly_revenue", "top_products", "customer_analysis", "operations", "forecast"):
            assert f'"{block}"' in prompt


class TestSectionContract:
    def test_valid_reply_parses_in_order(self):
        sections = parse_sections(VALID_REPLY)
        assert sections is not None
        assert tuple(sections) == ANSWER_SECTIONS
        assert sections["Direct answer"].startswith("Sports")

    def test_bold_and_numbered_headings_parse(self):
        text = VALID_REPLY.replace("Direct answer", "**1. Direct answer**")
        text = text.replace("Evidence", "**2. Evidence**")
        text = text.replace("Interpretation", "### 3. Interpretation")
        text = text.replace("Limits", "**Limits:**")
        text = text.replace("Next action", "5) Next action")
        sections = parse_sections(text)
        assert sections is not None
        assert tuple(sections) == ANSWER_SECTIONS

    def test_inline_heading_body_parses(self):
        text = (
            "Direct answer: Sports leads on margin at 55.1 percent.\n"
            "Evidence: Gross margin by category over Jan 2022 to Dec 2024.\n"
            "Interpretation: The gap is wide enough to matter for pricing.\n"
            "Limits: Gross profit only, no operating costs.\n"
            "Next action: Re-check the five largest Sports SKUs next quarter."
        )
        sections = parse_sections(text)
        assert sections is not None
        assert sections["Direct answer"].startswith("Sports leads")
        assert sections["Next action"].startswith("Re-check")

    def test_body_line_starting_with_a_label_word_is_not_a_heading(self):
        text = VALID_REPLY.replace(
            "Sports leads on gross profit, and Beauty carries the thinnest margin.",
            "Evidence from the last four quarters points the same way.",
        )
        sections = parse_sections(text)
        assert sections is not None
        assert "Evidence from the last four quarters" in sections["Direct answer"]

    def test_missing_section_is_rejected(self):
        text = VALID_REPLY.split("Limits")[0] + "Next action\nDo the next thing now."
        assert parse_sections(text) is None

    def test_out_of_order_sections_are_rejected(self):
        swapped = (
            "Evidence\nSome evidence here.\n\n"
            "Direct answer\nSome direct answer.\n\n"
            "Interpretation\nSome interpretation.\n\n"
            "Limits\nSome limits.\n\n"
            "Next action\nSome action."
        )
        assert parse_sections(swapped) is None

    def test_duplicate_section_is_rejected(self):
        text = VALID_REPLY + "\n\nEvidence\nA second evidence block."
        assert parse_sections(text) is None

    def test_empty_section_body_is_rejected(self):
        text = VALID_REPLY.replace(
            "The gap is large enough that a pricing review in Beauty would move the blended margin.",
            "",
        )
        assert parse_sections(text) is None

    def test_plain_text_reply_is_rejected(self):
        assert parse_sections("Revenue looks fine overall.") is None

    def test_short_limits_body_is_accepted(self):
        text = VALID_REPLY.replace(
            "Figures come from the synthetic seeded dataset. Gross profit is not net profit.",
            "None.",
        )
        sections = parse_sections(text)
        assert sections is not None
        assert sections["Limits"] == "None."


class TestAskIntegration:
    def _ask_with(self, text):
        previous = AnalyticsAIService._gemini_model
        AnalyticsAIService._gemini_model = None
        try:
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch(
                "app.services.analytics_ai_service.genai.Client",
                return_value=_client_returning(text),
            ):
                return AnalyticsAIService.ask("Which category has the weakest margin?")
        finally:
            AnalyticsAIService._gemini_model = previous

    def test_valid_model_reply_is_accepted(self):
        result = self._ask_with(VALID_REPLY)
        assert result["llm_status"] == "ok"
        assert result["refused"] is False
        assert tuple(result["answer_sections"]) == ANSWER_SECTIONS
        assert result["gemini_response"].startswith("Direct answer\nSports")

    def test_model_evidence_is_replaced_by_computed_figures(self):
        invented = VALID_REPLY.replace(
            "Revenue is 59,283,619.32 across 9,933 delivered or processing orders. "
            "Gross margin is 54.0%.",
            "Revenue is 999,999,999.99 and margin is 99.9%.",
        )
        result = self._ask_with(invented)
        evidence = result["answer_sections"]["Evidence"]
        assert "59,283,619" in evidence
        assert "999,999,999" not in evidence

    def test_contract_violation_falls_back_to_computed_answer(self):
        result = self._ask_with("Revenue is about 5.9 crore and margins look healthy.")
        assert result["llm_status"] == "fallback"
        assert tuple(result["answer_sections"]) == ANSWER_SECTIONS
        assert "fixed rules" in result["gemini_response"]
        assert "59,283,619" in result["gemini_response"]

    def test_provider_error_falls_back_without_leaking_details(self):
        AnalyticsAIService._gemini_model = None
        client = MagicMock()
        client.models.generate_content.side_effect = Exception("API timeout")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch(
            "app.services.analytics_ai_service.genai.Client", return_value=client
        ):
            result = AnalyticsAIService.ask("Which category has the weakest margin?")

        assert result["llm_status"] == "fallback"
        assert "API timeout" not in result["gemini_response"]
        assert "unavailable" in result["answer_sections"]["Limits"]
        assert tuple(result["answer_sections"]) == ANSWER_SECTIONS

    def test_missing_key_raises_for_the_endpoint_to_return_503(self):
        AnalyticsAIService._gemini_model = None
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() != "GEMINI_API_KEY"
        }
        with patch.dict(os.environ, env, clear=True):
            with pytest.raises(ValueError, match="GEMINI_API_KEY"):
                AnalyticsAIService.ask("Which category has the weakest margin?")


class TestRefusalEndpoint:
    def test_api_returns_refusal_as_a_valid_answer(self):
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)
        resp = client.post(
            "/api/v1/ai/ai-analyst",
            json={"question": "What is my customer acquisition cost?"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["refused"] is True
        assert body["llm_status"] == "refused"
        assert tuple(body["answer_sections"]) == ANSWER_SECTIONS

    def test_api_returns_503_when_the_key_is_missing(self):
        from fastapi.testclient import TestClient
        from app.main import app

        AnalyticsAIService._gemini_model = None
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() != "GEMINI_API_KEY"
        }
        with patch.dict(os.environ, env, clear=True):
            resp = TestClient(app).post(
                "/api/v1/ai/ai-analyst",
                json={"question": "Which category has the weakest margin?"},
            )
        assert resp.status_code == 503


class TestLiveProviderScript:
    def test_script_skips_cleanly_without_a_key(self):
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() != "GEMINI_API_KEY"
        }
        result = subprocess.run(
            [sys.executable, os.path.join(BASE, "scripts", "check_gemini_live.py")],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        assert result.returncode == 0, result.stderr
        assert "SKIP" in result.stdout


class TestDashboardWiring:
    """The chat must try the API first and keep the offline engine as fallback."""

    def test_all_dashboard_copies_wire_api_then_fallback(self):
        copies = (
            "index.html",
            "dashboard.html",
            "dashboard/dashboard.html",
            "dashboard/index.html",
        )
        for rel in copies:
            with open(os.path.join(BASE, rel), encoding="utf-8") as fh:
                html = fh.read()
            assert "/api/v1/ai/ai-analyst" in html, rel
            assert "askAnalystAPI(question)" in html, rel
            # The offline engine must sit inside the catch block, not just
            # appear anywhere in the file (its own definition would match).
            catch_at = html.index("}).catch(function")
            fallback_at = html.index("generateOfflineAnswer(question)", catch_at)
            finally_at = html.index(".finally(function", catch_at)
            assert catch_at < fallback_at < finally_at, rel
