"""Deterministic contract for the AI analyst.

Python decides three things before Gemini is called:

1. Whether the dataset can answer the question at all. Questions about net
   profit, marketing spend, competitors, traffic, campaign results or
   inventory are refused with a stated reason instead of being guessed at.
2. Which metric family the question belongs to, so the prompt carries only
   the blocks the model needs.
3. The shape of the answer: five labelled sections. A model reply that is
   missing a section is replaced by a fallback assembled from the same
   computed numbers.
"""
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, Optional, Tuple

if TYPE_CHECKING:  # pragma: no cover - import cycle guard
    from app.services.analytics_ai_service import AnalysisResult

ANSWER_SECTIONS = (
    "Direct answer",
    "Evidence",
    "Interpretation",
    "Limits",
    "Next action",
)


@dataclass(frozen=True)
class Refusal:
    topic: str
    missing: str
    instead: str


@dataclass(frozen=True)
class Scope:
    families: Tuple[str, ...]
    refusal: Optional[Refusal] = None


# Checked before families. A question can mention "profit" and still be about
# a field this dataset does not hold, so the refusal pass runs first. The
# patterns are keyed by topic so inserting one cannot silently relabel another.
_REFUSALS = {
    "net profit": Refusal(
        topic="net profit",
        missing="operating expenses, payroll, taxes or any cost below gross profit",
        instead=(
            "Ask for gross profit or gross margin, which are supported. To answer "
            "net profit, add an operating-expense and tax source."
        ),
    ),
    "marketing efficiency": Refusal(
        topic="marketing efficiency",
        missing="marketing or advertising spend, so CAC and ROAS cannot be computed",
        instead=(
            "Ask which categories or products carry the strongest gross margin. "
            "To answer CAC or ROAS, add campaign spend by channel."
        ),
    ),
    "competitors": Refusal(
        topic="competitors",
        missing="competitor, market-share or industry-benchmark data",
        instead=(
            "Ask how this catalogue compares against itself, for example category "
            "margin against the business average. To answer market questions, add "
            "a competitor or benchmark source."
        ),
    ),
    "storefront traffic": Refusal(
        topic="storefront traffic",
        missing="website traffic, session or conversion data; order counts are not visits",
        instead=(
            "Ask about the order funnel (placed, delivered, returned, cancelled), "
            "which the data does support. To answer traffic or conversion questions, "
            "add a web-analytics export."
        ),
    ),
    "campaign results": Refusal(
        topic="campaign results",
        missing="any executed campaign; the win-back experiment exists only as a design",
        instead=(
            "Ask about customer segments or churn labels, which the data supports. "
            "To answer campaign questions, run the experiment and load its outcomes."
        ),
    ),
    "inventory": Refusal(
        topic="inventory",
        missing="inventory movement history; the dataset holds one static stock snapshot per SKU",
        instead=(
            "Ask which products earn the most gross profit. To answer inventory "
            "questions, add stock movements or a stock snapshot per period."
        ),
    ),
}

_REFUSAL_PATTERNS = {
    "net profit": re.compile(
        r"\bnet (profit|income|margin|earnings)\b"
        r"|\bbottom[- ]line (profit|income|earnings|after tax)\b"
        r"|\bprofit after (tax|taxes|expenses?|opex)\b"
        r"|\bafter[- ]tax profit\b",
        re.I,
    ),
    "marketing efficiency": re.compile(
        r"\b(marketing|ad|advertising|promo(tion)?)[ -](spend|budget|cost)\b"
        r"|\bcac\b"
        r"|\bcustomer acquisition cost\b"
        r"|\bcost per (acquisition|lead)\b"
        r"|\broas\b"
        r"|\breturn on ad spend\b",
        re.I,
    ),
    "competitors": re.compile(
        r"\bcompetitors?\b|\bcompetition\b|\bmarket share\b"
        r"|\bindustry benchmark\b",
        re.I,
    ),
    "storefront traffic": re.compile(
        r"\b(website|site|storefront|web) traffic\b"
        r"|\btraffic\b|\bvisitors?\b|\bsessions?\b|\bpage ?views?\b"
        r"|\b(storefront|site|website|web) conversions?\b"
        r"|\bbounce rate\b",
        re.I,
    ),
    # The dataset holds no campaign of any kind, so word order should not matter.
    "campaign results": re.compile(r"\bcampaigns?\b", re.I),
    "inventory": re.compile(r"\binventory\b|\bstock ?outs?\b|\brestock(ing)?\b", re.I),
}

# Family name -> pattern. "overview" is the default when nothing specific matches.
_FAMILIES = (
    ("revenue", re.compile(r"\brevenue\b|\bsales\b|\baov\b|\border value\b", re.I)),
    ("products", re.compile(
        r"\bproducts?\b|\bskus?\b|\bcategor(y|ies)\b|\bbest[- ]?sell\w*"
        r"|\btop[- ]selling\b|\bprofitab\w*|\bmargin\b",
        re.I,
    )),
    ("customers", re.compile(
        r"\bcustomers?\b|\bsegments?\b|\brfm\b|\bchurn\b|\bretention\b"
        r"|\bcohorts?\b|\bloyal\w*|\brepeat\b|\bwin[- ]?back\b"
        r"|\binactive\b|\bat[- ]risk\b",
        re.I,
    )),
    ("operations", re.compile(
        r"\borders?\b|\breturns?\b|\brefunds?\b|\bcancel\w*|\bdelivery\b"
        r"|\bshipping\b|\bstatus\b|\bfulfil\w*|\bfunnel\b",
        re.I,
    )),
    ("forecast", re.compile(
        r"\bforecast\w*|\bpredict\w*|\bprojections?\b"
        r"|\bnext (month|quarter|year)\b|\bseasonal\w*",
        re.I,
    )),
)


def scope_question(question: str) -> Scope:
    """Return a refusal or the metric families the question touches."""
    for topic, pattern in _REFUSAL_PATTERNS.items():
        if pattern.search(question):
            return Scope(families=(), refusal=_REFUSALS[topic])

    families = [name for name, pattern in _FAMILIES if pattern.search(question)]
    return Scope(families=tuple(families) or ("overview",))


_HEADER_RE = re.compile(
    r"^\s*(?:[-*+]\s*)?(?:#{1,6}\s*)?(?:\*\*)?\s*(?:(\d+)[.)]?\s+)?"
    r"(Direct answer|Evidence|Interpretation|Limits|Next action)"
    r"\s*(?:\*\*)?\s*(?::\s*(?:\*\*)?|\s*$)"
    r"\s*(.*)$",
    re.I,
)
_CANONICAL = {name.lower(): name for name in ANSWER_SECTIONS}


def parse_sections(text: str) -> Optional[Dict[str, str]]:
    """Split a model reply into the five contract sections.

    Returns None when a heading is missing, duplicated, out of order or has an
    empty body. The caller then uses the deterministic fallback.
    """
    if not text:
        return None

    sections: Dict[str, str] = {}
    current = None
    for line in text.splitlines():
        match = _HEADER_RE.match(line)
        if match:
            name = _CANONICAL[match.group(2).strip().lower()]
            if name in sections:
                return None
            current = name
            inline = match.group(3).strip()
            sections[name] = f"{inline}\n" if inline else ""
            continue
        if current:
            sections[current] += line + "\n"

    cleaned = {name: body.strip() for name, body in sections.items()}
    if tuple(cleaned) != ANSWER_SECTIONS:
        return None
    # "None." is a legitimate Limits answer; other sections need real prose.
    if any(not body for body in cleaned.values()):
        return None
    if any(len(body) < 10 for name, body in cleaned.items() if name != "Limits"):
        return None
    return cleaned


def render_sections(sections: Dict[str, str]) -> str:
    """Render the five sections as the plain text the dashboard displays."""
    return "\n\n".join(
        f"{name}\n{sections[name].strip()}" for name in ANSWER_SECTIONS
    )


def refusal_sections(refusal: Refusal) -> Dict[str, str]:
    """Five-part answer for a question the dataset cannot support."""
    return {
        "Direct answer": f"I can't answer that from this dataset. It holds no {refusal.missing}.",
        "Evidence": (
            "The data covers orders, order lines, products and customers. Gross "
            "profit is revenue minus product cost; nothing below that line exists."
        ),
        "Interpretation": (
            f"A {refusal.topic} figure would have to be invented, which is worse "
            "than no answer. The question was stopped instead."
        ),
        "Limits": (
            "Refused before any model call, so no language model was given a "
            "chance to fill the gap with plausible numbers."
        ),
        "Next action": f"{refusal.instead} The question was not sent to the model.",
    }


def evidence_block(analysis: "AnalysisResult") -> str:
    """The verified figures every answer's Evidence section is built from.

    Python owns this text. A model reply keeps its own Evidence briefly, then
    the service overwrites that section here, so an invented number cannot be
    presented as evidence.
    """
    kpis = analysis.kpis
    period = f"{analysis.data_period['start']} to {analysis.data_period['end']}"
    return "\n".join([
        f"Period: {period}.",
        f"Revenue: Rs {kpis.total_revenue:,.0f}.",
        f"Gross profit: Rs {kpis.total_profit:,.0f} ({kpis.gross_margin_pct:.1f}% margin).",
        f"Orders: {kpis.total_orders:,}. Active customers: {kpis.active_customers:,}. "
        f"Average order value: Rs {kpis.aov:,.0f}.",
        f"Top category: {kpis.top_category}. Top region: {kpis.top_region}.",
    ])


def fallback_sections(analysis: "AnalysisResult") -> Dict[str, str]:
    """Five-part answer assembled from computed figures when the model fails."""
    kpis = analysis.kpis
    status = analysis.business_status
    question = analysis.question.strip()

    if kpis.gross_margin_pct < 50:
        next_action = (
            f"Take the weakest-margin category behind {kpis.top_category} and check "
            "discount depth before changing any price."
        )
    else:
        next_action = (
            f"Pick the five largest SKUs in {kpis.top_category} and repeat the "
            "margin check on each before the next pricing review."
        )

    limits = (
        "Every figure is computed from the synthetic, seeded dataset. Gross profit "
        "is revenue minus product cost, not net income. Revenue covers Delivered "
        "and Processing orders only. Model prose was unavailable, so this answer "
        "was assembled from fixed rules."
    )

    return {
        "Direct answer": (
            f'For "{question}" the verified figures are below. A written '
            "interpretation is unavailable, so no claim is made beyond them."
        ),
        "Evidence": evidence_block(analysis),
        "Interpretation": (
            f"Rule-based read: revenue is {status.revenue_status.lower()}, "
            f"profitability is {status.profitability_status.lower()}, sales are "
            f"{status.sales_status.lower()} and operations are "
            f"{status.operational_status.lower()}. These labels come from fixed "
            "thresholds, not from a model."
        ),
        "Limits": limits,
        "Next action": next_action,
    }
