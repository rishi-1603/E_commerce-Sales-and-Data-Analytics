"""
test_order_health_analysis.py -- pins the return analysis and its grain rules

The failure modes this guards against are quiet ones:

  * a return rate computed on master_orders.csv, which has no returns in it
  * returned/placed quietly swapped for returned/(delivered+returned)
  * shipping_cost summed after a line-item join, inflating it ~2.1x
  * gross basket value described as a realized loss

The grain guards are tested by feeding them deliberately broken frames, because
a guard nothing exercises is a guard nobody knows still works.

Run:  python -m pytest tests/test_order_health_analysis.py -v
"""
import json
import os
import sys

import pandas as pd
import pytest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "python", "operations"))

REPORT = os.path.join(BASE, "reports", "order_health_analysis.json")
REPORT_MD = os.path.join(BASE, "reports", "order_health_analysis.md")
ORDERS = os.path.join(BASE, "data", "raw", "orders.csv")
ITEMS = os.path.join(BASE, "data", "raw", "order_items.csv")


def _module():
    import order_health_analysis
    return order_health_analysis


@pytest.fixture(scope="module")
def report():
    assert os.path.exists(REPORT), "run python/operations/order_health_analysis.py first"
    with open(REPORT, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def orders():
    return pd.read_csv(ORDERS)


@pytest.fixture(scope="module")
def items():
    return pd.read_csv(ITEMS)


def test_orders_are_order_grain(orders):
    assert orders["order_id"].is_unique
    assert len(orders) == 12000


def test_items_are_line_grain(items, orders):
    assert len(items) > len(orders)
    assert items["order_id"].nunique() == len(orders)


def test_order_grain_guard_rejects_duplicate_orders(orders):
    oh = _module()
    duped = pd.concat([orders, orders.head(1)], ignore_index=True)
    with pytest.raises(ValueError, match="not at order grain"):
        oh.assert_order_grain(duped)


def test_line_grain_guard_rejects_duplicate_lines(items):
    """Duplicate (order_id, item_id) rows would double basket value silently."""
    oh = _module()
    duped = pd.concat([items, items.head(1)], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        oh.assert_line_grain(duped)


def test_line_grain_guard_rejects_order_grain_input(orders):
    oh = _module()
    with pytest.raises(ValueError, match="order grain"):
        oh.assert_line_grain(orders.head(100))


def test_status_guard_rejects_unknown_status(orders):
    oh = _module()
    odd = orders.copy()
    odd.loc[odd.index[0], "status"] = "Lost"
    with pytest.raises(ValueError, match="unrecognised"):
        oh.status_counts(odd)


def test_processed_file_cannot_answer_returns():
    """The reason this module reads raw: the processed file has no returns."""
    processed = pd.read_csv(os.path.join(BASE, "data", "processed", "master_orders.csv"))
    assert "Returned" not in set(processed["status"].unique())


def test_denominator_counts(report):
    c = report["status_counts"]
    assert c["placed"] == 12000
    assert c["returned"] == 1223
    assert c["delivered"] == 9312
    assert c["cancelled"] == 844
    assert c["processing"] == 621
    assert c["delivered"] + c["returned"] + c["cancelled"] + c["processing"] == c["placed"]


def test_returned_over_placed(report):
    block = report["status_counts"]["returned_over_placed"]
    assert block["numerator"] == 1223
    assert block["denominator"] == 12000
    assert block["rate_pct"] == pytest.approx(10.1917, abs=1e-4)


def test_returned_over_resolved_is_a_different_denominator(report):
    block = report["status_counts"]["returned_over_resolved"]
    assert block["denominator"] == 10535
    assert block["rate_pct"] == pytest.approx(11.6089, abs=1e-4)
    # The two must not collapse into each other.
    assert block["denominator"] != report["status_counts"]["returned_over_placed"]["denominator"]


def test_join_does_not_change_order_grain(report):
    assert report["grain"]["orders_per_order_id"] == 1.0
    assert report["grain"]["items_per_order"] > 2.0
    assert report["grain"]["orders_without_line_items"] == 0


def test_shipping_is_counted_once_per_order(report):
    ship = report["shipping"]
    assert ship["all_orders"]["inflation_factor"] > 2.0
    # The correct figure must be the smaller one.
    assert (
        ship["all_orders"]["shipping_order_grain"]
        < ship["all_orders"]["shipping_line_grain_naive"]
    )


def test_shipping_recomputed_from_source(report, orders):
    expected = orders["shipping_cost"].sum()
    # rel=0 keeps the tolerance at the stated 1 paisa; approx()'s default
    # relative term would widen it to about 9 paise on this total.
    assert report["shipping"]["all_orders"]["shipping_order_grain"] == pytest.approx(
        expected, abs=0.01, rel=0
    )


def test_returned_value_recomputed_from_source(report, items, orders):
    returned_ids = set(orders.loc[orders["status"] == "Returned", "order_id"])
    expected = items.loc[items["order_id"].isin(returned_ids), "line_total"].sum()
    assert report["value"]["returned"]["gross_basket_value"] == pytest.approx(
        expected, abs=0.01, rel=0
    )


def test_markdown_states_both_denominators():
    """The prose report must not drop one of the two rates."""
    with open(REPORT_MD, encoding="utf-8") as f:
        text = f.read()
    assert "1,223 / 12,000 | 10.19%" in text
    assert "1,223 / 10,535 | 11.61%" in text
    assert "not realized losses" in text
    assert "never shipped" in text


def test_value_is_labelled_not_a_realized_loss(report):
    for key in ("returned", "cancelled"):
        assert "not a realized loss" in report["value"][key]["label"]
    assert "not a realized loss" in report["methodology"]["value_definition"].lower()


def test_report_never_claims_a_realized_loss(report):
    """No field may assert that the basket value was actually lost."""
    text = json.dumps(report).lower()
    assert "realized_loss" not in text
    assert "profit_at_risk" not in text
    assert "written off" not in text
