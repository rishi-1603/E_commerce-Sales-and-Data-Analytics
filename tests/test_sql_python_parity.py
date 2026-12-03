"""
test_sql_python_parity.py -- pins the pandas half of the SQL/Python parity check

The PostgreSQL half needs a live server, so it runs in CI's `sql-parity` job.
Everything checkable without a database is pinned here: the pandas numbers
against the claims registry, the one-paisa tolerance, and the fact that a
mismatch actually fails the report instead of being rounded away.

Run:  python -m pytest tests/test_sql_python_parity.py -v
"""
import json
import os
import sys

import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))

import sql_python_parity as parity  # noqa: E402


@pytest.fixture(scope="module")
def metrics():
    return parity.python_metrics(*parity.load_csvs())


@pytest.fixture(scope="module")
def claims():
    with open(os.path.join(BASE, "data", "claims.json"), encoding="utf-8") as f:
        return {c["metric_id"]: c["value"] for c in json.load(f)["claims"]}


def test_python_side_matches_the_claims_registry(metrics, claims):
    """If pandas and the published claims disagree, one of them is wrong."""
    assert metrics["revenue"] == pytest.approx(claims["ecom_sales_revenue"], abs=0.01)
    assert metrics["customers_valid"] == claims["ecom_customer_base"]
    assert metrics["orders_valid"] == 9933
    assert metrics["returned_orders"] == 1223
    assert metrics["line_math_violations"] == 0


def test_category_and_region_sums_reconcile_to_revenue(metrics):
    assert sum(metrics["category_revenue"].values()) == pytest.approx(
        metrics["revenue"], abs=0.01
    )
    assert sum(metrics["region_revenue"].values()) == pytest.approx(
        metrics["revenue"], abs=0.01
    )


def test_money_tolerance_is_one_paisa():
    assert parity._check("m", "money", 100.00, 100.009)["passed"] is True
    assert parity._check("m", "money", 100.00, 100.02)["passed"] is False


def test_counts_must_match_exactly():
    assert parity._check("m", "count", 10, 10)["passed"] is True
    assert parity._check("m", "count", 10, 11)["passed"] is False


def test_a_two_paisa_gap_fails_the_report(metrics):
    sql = dict(metrics)
    py = dict(metrics)
    py["revenue"] = round(metrics["revenue"] + 0.02, 2)
    checks = parity.compare_metrics(sql, py)
    failed = [c["metric"] for c in checks if not c["passed"]]
    assert failed == ["revenue"]
    assert parity.build_report(checks, "test")["status"] == "FAIL"


def test_a_missing_group_fails_the_report(metrics):
    sql = dict(metrics)
    py = dict(metrics)
    py["category_revenue"] = dict(metrics["category_revenue"])
    py["category_revenue"].pop(sorted(py["category_revenue"])[0])
    checks = parity.compare_metrics(sql, py)
    failed = [c["metric"] for c in checks if not c["passed"]]
    assert len(failed) == 1
    assert failed[0].startswith("category_revenue.")


def test_clean_report_passes_and_serialises(metrics):
    report = parity.build_report(parity.compare_metrics(metrics, metrics), "test")
    assert report["status"] == "PASS"
    assert report["checks_failed"] == 0
    assert report["checks_total"] == (
        len(parity.SCALARS)
        + len(metrics["category_revenue"])
        + len(metrics["region_revenue"])
    )
    assert json.loads(json.dumps(report)) == report
