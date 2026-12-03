"""
order_health_analysis.py -- returns and cancellations measured at the right grain

The analysis-ready file (data/processed/master_orders.csv) only keeps Delivered
and Processing orders. That is correct for revenue work and useless for return
work: run a return rate against it and you get zero.

So this reads the order-grain source (data/raw/orders.csv) and the line-item
source (data/raw/order_items.csv) separately, and is explicit about which is
which:

  * orders.csv      -- one row per order, carries status and shipping_cost
  * order_items.csv -- about 2.1 rows per order, carries line_total and cost

Two mistakes this file is built to prevent:

  1. Dividing by the wrong denominator. "Returned / placed" and
     "returned / (delivered + returned)" are different questions and produce
     different numbers. Both are reported, labelled, with their numerator and
     denominator spelled out.

  2. Summing shipping_cost after joining to line items. Shipping is charged
     once per order. Join first and you count it once per item -- roughly 2.1x
     here. The inflated figure is computed on purpose and reported next to the
     correct one so the size of the error is visible.

Value figures are pre-refund order value after discount, not loss. A returned
item can be resold and its cost recovered; calling that a realized loss
overstates the damage.

Outputs
  reports/order_health_analysis.json   (machine-readable, pinned by tests)
  reports/order_health_analysis.md

Run:  python python/operations/order_health_analysis.py
"""
import json
import os
import sys

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(BASE, "data", "raw")
REPORTS = os.path.join(BASE, "reports")
os.makedirs(REPORTS, exist_ok=True)


def assert_order_grain(orders):
    """One row per order is a precondition, not an assumption."""
    if not orders["order_id"].is_unique:
        raise ValueError(
            "orders is not at order grain: %d rows, %d distinct order_id"
            % (len(orders), orders["order_id"].nunique())
        )


def assert_line_grain(items):
    if items.empty:
        raise ValueError("order_items is empty")
    per_order = items.groupby("order_id").size()
    if per_order.max() < 2:
        raise ValueError("order_items looks like order grain; expected line items")
    # groupby(order_id).sum() would quietly collapse duplicate lines and double
    # the basket value, so the duplicates are refused rather than summed.
    dupes = int(items.duplicated(["order_id", "item_id"]).sum())
    if dupes:
        raise ValueError("order_items has %d duplicate (order_id, item_id) rows" % dupes)


def load_orders():
    orders = pd.read_csv(os.path.join(RAW, "orders.csv"), parse_dates=["order_date"])
    assert_order_grain(orders)
    return orders


def load_items():
    items = pd.read_csv(os.path.join(RAW, "order_items.csv"))
    assert_line_grain(items)
    return items


def status_counts(orders):
    placed = int(len(orders))
    counts = orders["status"].value_counts().to_dict()
    returned = int(counts.get("Returned", 0))
    delivered = int(counts.get("Delivered", 0))
    cancelled = int(counts.get("Cancelled", 0))
    processing = int(counts.get("Processing", 0))

    # Two legitimate denominators. Neither is "the" return rate.
    by_placed = returned / placed if placed else float("nan")
    resolved = delivered + returned
    by_resolved = returned / resolved if resolved else float("nan")

    # A fifth status (or a casing typo) would vanish from the table while still
    # counting toward placed, so the four known states must account for all rows.
    accounted = delivered + returned + cancelled + processing
    if accounted != placed:
        raise ValueError(
            "unrecognised order statuses: %d orders outside the four known states"
            % (placed - accounted)
        )

    return {
        "placed": placed,
        "delivered": delivered,
        "returned": returned,
        "cancelled": cancelled,
        "processing": processing,
        "returned_over_placed": {
            "numerator": returned,
            "denominator": placed,
            "rate_pct": round(by_placed * 100, 4),
            "question": "Of every order placed, what share came back?",
        },
        "returned_over_resolved": {
            "numerator": returned,
            "denominator": resolved,
            "rate_pct": round(by_resolved * 100, 4),
            "question": "Of orders that were delivered or returned, what share came back?",
        },
        "cancelled_over_placed": {
            "numerator": cancelled,
            "denominator": placed,
            "rate_pct": round(cancelled / placed * 100, 4) if placed else float("nan"),
            "question": "Of every order placed, what share was cancelled before shipping?",
        },
    }


def basket_value(orders, items):
    """Attach line totals to orders, then aggregate back to one row per order."""
    line_totals = items.groupby("order_id", as_index=False)["line_total"].sum()
    merged = orders.merge(line_totals, on="order_id", how="left")
    if len(merged) != len(orders):
        raise ValueError(
            "join changed the grain: %d orders in, %d rows out" % (len(orders), len(merged))
        )
    # An order with no lines would silently enter the mean as a zero-value
    # basket, so the count is carried into the report rather than assumed away.
    missing = int(merged["line_total"].isna().sum())
    merged["line_total"] = merged["line_total"].fillna(0.0)

    out = {}
    for status in ("Returned", "Cancelled"):
        sub = merged[merged["status"] == status]
        n_orders = int(len(sub))
        value = float(sub["line_total"].sum())
        out[status.lower()] = {
            "orders": n_orders,
            "gross_basket_value": round(value, 2),
            "mean_basket_value": round(value / n_orders, 2) if n_orders else 0.0,
            "label": "pre-refund order value after discount, not a realized loss",
        }
    return out, missing


def shipping_grain_check(orders, items):
    """
    Shipping is billed once per order. Sum it after a line-item join and it is
    counted once per item. Both figures are reported so the error is visible.
    """
    joined = orders.merge(items[["order_id"]], on="order_id", how="left")
    rows_per_order = joined.groupby("order_id").size()
    inflation = float(rows_per_order.mean())

    correct_total = float(orders["shipping_cost"].sum())
    naive_total = float(joined["shipping_cost"].sum())

    per_status = {}
    for status in ("Returned", "Cancelled"):
        correct = orders.loc[orders["status"] == status, "shipping_cost"].sum()
        naive = joined.loc[joined["status"] == status, "shipping_cost"].sum()
        per_status[status.lower()] = {
            "orders": int((orders["status"] == status).sum()),
            "shipping_order_grain": round(float(correct), 2),
            "shipping_line_grain_naive": round(float(naive), 2),
            "inflation_factor": round(float(naive / correct), 4) if correct else None,
        }

    return {
        "rows_per_order_mean": round(inflation, 4),
        "all_orders": {
            "shipping_order_grain": round(correct_total, 2),
            "shipping_line_grain_naive": round(naive_total, 2),
            "inflation_factor": round(naive_total / correct_total, 4) if correct_total else None,
        },
        "by_status": per_status,
        "rule": "sum shipping_cost from orders only, never after joining to order_items",
    }


def build():
    orders = load_orders()
    items = load_items()
    value, orders_without_lines = basket_value(orders, items)

    report = {
        "methodology": {
            "order_source": "data/raw/orders.csv (one row per order)",
            "line_source": "data/raw/order_items.csv (one row per item)",
            "why_raw": (
                "data/processed/master_orders.csv keeps only Delivered and Processing "
                "orders, so it cannot answer return questions"
            ),
            "value_definition": (
                "pre-refund order value after discount, for orders in a status. "
                "Not a realized loss: returned goods may be resold and item cost "
                "may be recovered."
            ),
        },
        "grain": {
            "orders_rows": int(len(orders)),
            "order_items_rows": int(len(items)),
            "orders_per_order_id": round(len(orders) / orders["order_id"].nunique(), 4),
            "items_per_order": round(len(items) / len(orders), 4),
            "orders_without_line_items": orders_without_lines,
        },
        "status_counts": status_counts(orders),
        "value": value,
        "shipping": shipping_grain_check(orders, items),
    }
    return report


def write_markdown(report, path):
    c = report["status_counts"]
    v = report["value"]
    s = report["shipping"]

    lines = []
    a = lines.append
    a("# Order health: returns and cancellations")
    a("")
    a("Source: `data/raw/orders.csv` (order grain) and `data/raw/order_items.csv` (line grain).")
    a("The processed file keeps only Delivered and Processing orders, so it cannot be used here.")
    a("")
    a("## Order outcomes")
    a("")
    a("| Status | Orders |")
    a("|---|---|")
    a(f"| Delivered | {c['delivered']:,} |")
    a(f"| Returned | {c['returned']:,} |")
    a(f"| Cancelled | {c['cancelled']:,} |")
    a(f"| Processing | {c['processing']:,} |")
    a(f"| **Placed** | **{c['placed']:,}** |")
    a("")
    a("## Return rate depends on the denominator")
    a("")
    a("| Measure | Calculation | Rate |")
    a("|---|---|---|")
    a(
        f"| Returned / placed | {c['returned_over_placed']['numerator']:,} / "
        f"{c['returned_over_placed']['denominator']:,} | "
        f"{c['returned_over_placed']['rate_pct']:.2f}% |"
    )
    a(
        f"| Returned / (delivered + returned) | {c['returned_over_resolved']['numerator']:,} / "
        f"{c['returned_over_resolved']['denominator']:,} | "
        f"{c['returned_over_resolved']['rate_pct']:.2f}% |"
    )
    a(
        f"| Cancelled / placed | {c['cancelled_over_placed']['numerator']:,} / "
        f"{c['cancelled_over_placed']['denominator']:,} | "
        f"{c['cancelled_over_placed']['rate_pct']:.2f}% |"
    )
    a("")
    a("The first answers *how much of everything we sold came back*. The second")
    a("answers *how much of what was delivered or returned came back*, leaving out")
    a("both cancelled orders and orders still in flight. Quoting one as \"the\" return")
    a("rate without saying which is the usual way this number gets misused.")
    a("")
    a("## Basket value")
    a("")
    a("| Status | Orders | Pre-refund order value | Mean basket |")
    a("|---|---|---|---|")
    for key in ("returned", "cancelled"):
        row = v[key]
        a(
            f"| {key.title()} | {row['orders']:,} | "
            f"{row['gross_basket_value']:,.2f} | {row['mean_basket_value']:,.2f} |"
        )
    a("")
    a("These are pre-refund order values after discount, not realized losses. A")
    a("returned item can be resold and its cost recovered, so booking the full")
    a("basket as lost overstates the damage. If `shipping_cost` is carrier spend,")
    a("that is the clearest cost that does not come back; if it is what the")
    a("customer pays, a return refunds it and the assumption is wrong.")
    a("")
    a("## Shipping must not be multiplied by line count")
    a("")
    a(f"Orders average {s['rows_per_order_mean']:.2f} line items. Shipping is charged once")
    a("per order, so summing `shipping_cost` after joining to `order_items` counts it")
    a("once per item:")
    a("")
    a("| Scope | Order grain (correct) | Line grain (wrong) | Inflation |")
    a("|---|---|---|---|")

    def factor_text(value):
        return "n/a" if value is None else f"{value:.2f}x"

    a(
        f"| All orders | {s['all_orders']['shipping_order_grain']:,.2f} | "
        f"{s['all_orders']['shipping_line_grain_naive']:,.2f} | "
        f"{factor_text(s['all_orders']['inflation_factor'])} |"
    )
    for key in ("returned", "cancelled"):
        row = s["by_status"][key]
        a(
            f"| {key.title()} | {row['shipping_order_grain']:,.2f} | "
            f"{row['shipping_line_grain_naive']:,.2f} | "
            f"{factor_text(row['inflation_factor'])} |"
        )
    a("")
    a("Cancelled orders never shipped. Their row is included only so the arithmetic")
    a("is complete, not to claim a cost was incurred.")
    a("")
    a("Rule: aggregate `shipping_cost` from the order table before any join.")
    a("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    report = build()

    json_path = os.path.join(REPORTS, "order_health_analysis.json")
    md_path = os.path.join(REPORTS, "order_health_analysis.md")

    # JSON first: a formatting failure in the markdown must not block the numbers.
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    write_markdown(report, md_path)

    c = report["status_counts"]
    s = report["shipping"]
    print("\n-- Order health ------------------------------------------------")
    print(f"  Orders placed     : {c['placed']:,}")
    print(f"  Returned          : {c['returned']:,}  ({c['returned_over_placed']['rate_pct']:.2f}% of placed)")
    print(f"  Returned resolved : {c['returned_over_resolved']['rate_pct']:.2f}% "
          f"of {c['returned_over_resolved']['denominator']:,} delivered+returned")
    print(f"  Cancelled         : {c['cancelled']:,}  ({c['cancelled_over_placed']['rate_pct']:.2f}% of placed)")
    print(f"  Returned basket   : {report['value']['returned']['gross_basket_value']:,.2f} pre-refund")
    print(f"  Shipping on returns: {s['by_status']['returned']['shipping_order_grain']:,.2f} "
          f"(naive line-grain would say "
          f"{s['by_status']['returned']['shipping_line_grain_naive']:,.2f})")
    print(f"\n  Wrote {json_path}")
    print(f"  Wrote {md_path}")


if __name__ == "__main__":
    main()
