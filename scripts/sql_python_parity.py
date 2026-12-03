"""
sql_python_parity.py -- check that SQL and pandas agree on the headline numbers

The project keeps the same business logic in two places on purpose: PostgreSQL
for the SQL layer and pandas for the pipeline. That only helps if someone
checks the two against each other, so this script does it on the numbers a
reader is most likely to quote.

Both sides read the same four CSVs. PostgreSQL gets them through
`sql/01_database_schema.sql`; pandas reads them directly. Any gap over one
paisa (0.01 INR) is a bug in one of the implementations, not rounding.

Run after the schema has been created and the CSVs loaded:

    python scripts/sql_python_parity.py

Connection settings come from the standard PG* environment variables, or pass
--dsn. The JSON report is written to reports/sql_python_parity.json and the
process exits non-zero if anything is out of tolerance.
"""
import argparse
import json
import os

import pandas as pd
import psycopg2

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data", "raw")
OUT = os.path.join(BASE, "reports", "sql_python_parity.json")

TOLERANCE = 0.01

# Counts must match exactly; money gets the paisa tolerance.
SCALARS = [
    ("orders_valid", "count"),
    ("customers_valid", "count"),
    ("revenue", "money"),
    ("profit", "money"),
    ("aov", "money"),
    ("returned_orders", "count"),
    ("line_math_violations", "count"),
]

GROUPS = ["category_revenue", "region_revenue"]


def load_csvs(data_dir=DATA):
    customers = pd.read_csv(os.path.join(data_dir, "customers.csv"))
    products = pd.read_csv(os.path.join(data_dir, "products.csv"))
    orders = pd.read_csv(os.path.join(data_dir, "orders.csv"))
    items = pd.read_csv(os.path.join(data_dir, "order_items.csv"))
    return customers, products, orders, items


def python_metrics(customers, products, orders, items):
    """The same numbers the SQL layer produces, computed in pandas.

    Revenue and profit use valid orders only (Delivered + Processing). Returned
    and cancelled orders are counted separately so the return rate has a
    denominator, not folded into revenue.
    """
    valid = orders[orders["status"].isin(["Delivered", "Processing"])]
    joined = items.merge(
        valid[["order_id", "customer_id"]], on="order_id", how="inner"
    )

    orders_valid = int(joined["order_id"].nunique())
    revenue = float(joined["line_total"].sum())
    profit = float((joined["line_total"] - joined["cost_total"]).sum())

    with_products = joined.merge(
        products[["product_id", "category"]], on="product_id", how="left"
    )
    category = (
        with_products.groupby("category")["line_total"].sum().round(2).to_dict()
    )

    with_customers = joined.merge(
        customers[["customer_id", "region"]], on="customer_id", how="left"
    )
    region = (
        with_customers.groupby("region")["line_total"].sum().round(2).to_dict()
    )

    return {
        "orders_valid": orders_valid,
        "customers_valid": int(joined["customer_id"].nunique()),
        "revenue": round(revenue, 2),
        "profit": round(profit, 2),
        "aov": round(revenue / orders_valid, 2) if orders_valid else 0.0,
        "returned_orders": int((orders["status"] == "Returned").sum()),
        "line_math_violations": int(
            (abs(items["line_total"] - items["final_price"] * items["quantity"]) > TOLERANCE).sum()
        ),
        "category_revenue": {str(k): float(v) for k, v in category.items()},
        "region_revenue": {str(k): float(v) for k, v in region.items()},
    }


def sql_metrics(conn):
    """The same metrics, straight from PostgreSQL."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(DISTINCT o.order_id),
                   COUNT(DISTINCT o.customer_id),
                   COALESCE(SUM(oi.line_total), 0),
                   COALESCE(SUM(oi.line_total - oi.cost_total), 0)
            FROM valid_orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            """
        )
        orders_valid, customers_valid, revenue, profit = cur.fetchone()

        cur.execute(
            """
            SELECT p.category, SUM(oi.line_total)
            FROM valid_orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            JOIN products p ON p.product_id = oi.product_id
            GROUP BY p.category
            """
        )
        category = {str(name): float(total) for name, total in cur.fetchall()}

        cur.execute(
            """
            SELECT c.region, SUM(oi.line_total)
            FROM valid_orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            JOIN customers c ON c.customer_id = o.customer_id
            GROUP BY c.region
            """
        )
        region = {str(name): float(total) for name, total in cur.fetchall()}

        cur.execute("SELECT COUNT(*) FROM orders WHERE status = 'Returned'")
        returned_orders = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*) FROM order_items
            WHERE ABS(line_total - final_price * quantity) > %s
            """,
            (TOLERANCE,),
        )
        line_math_violations = int(cur.fetchone()[0])

    orders_valid = int(orders_valid)
    revenue = float(revenue)
    return {
        "orders_valid": orders_valid,
        "customers_valid": int(customers_valid),
        "revenue": round(revenue, 2),
        "profit": round(float(profit), 2),
        "aov": round(revenue / orders_valid, 2) if orders_valid else 0.0,
        "returned_orders": returned_orders,
        "line_math_violations": line_math_violations,
        "category_revenue": category,
        "region_revenue": region,
    }


def _check(metric, kind, sql_value, py_value):
    diff = abs(float(sql_value) - float(py_value))
    tolerance = 0.0 if kind == "count" else TOLERANCE
    return {
        "metric": metric,
        "kind": kind,
        "sql": sql_value,
        "python": py_value,
        "abs_diff": round(diff, 6),
        "tolerance": tolerance,
        "passed": diff <= tolerance,
    }


def compare_metrics(sql, py):
    """Pair the two metric dicts. Missing keys on either side fail."""
    checks = [_check(name, kind, sql[name], py[name]) for name, kind in SCALARS]
    for group in GROUPS:
        for key in sorted(set(sql[group]) | set(py[group])):
            checks.append(
                _check(
                    "%s.%s" % (group, key),
                    "money",
                    sql[group].get(key, 0.0),
                    py[group].get(key, 0.0),
                )
            )
    return checks


def build_report(checks, engine):
    failed = [c for c in checks if not c["passed"]]
    return {
        "status": "PASS" if not failed else "FAIL",
        "engine": engine,
        "tolerance_rupees": TOLERANCE,
        "checks_total": len(checks),
        "checks_failed": len(failed),
        "checks": checks,
    }


def print_table(checks):
    print("%-42s %16s %16s %8s  %s" % ("metric", "sql", "python", "diff", "result"))
    for c in checks:
        if c["kind"] == "count":
            sql_text = "%16d" % c["sql"]
            py_text = "%16d" % c["python"]
        else:
            sql_text = "%16.2f" % c["sql"]
            py_text = "%16.2f" % c["python"]
        print("%-42s %s %s %8.2f  %s" % (
            c["metric"], sql_text, py_text, c["abs_diff"],
            "PASS" if c["passed"] else "FAIL",
        ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default=None, help="libpq connection string")
    parser.add_argument("--data-dir", default=DATA)
    parser.add_argument("--out", default=OUT)
    args = parser.parse_args()

    py = python_metrics(*load_csvs(args.data_dir))

    conn = psycopg2.connect(args.dsn) if args.dsn else psycopg2.connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            engine = cur.fetchone()[0].split(",")[0]
            cur.execute(
                "SELECT current_database(), to_regclass('public.valid_orders')"
            )
            dbname, view = cur.fetchone()
        if view is None:
            raise SystemExit(
                "valid_orders is missing in database %r. Load the schema "
                "(sql/01_database_schema.sql) and point PGDATABASE at it."
                % dbname
            )
        sql = sql_metrics(conn)
    finally:
        conn.close()

    checks = compare_metrics(sql, py)
    report = build_report(checks, engine)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print_table(checks)
    print("\n%s: %d/%d checks within %.2f INR (%s)" % (
        report["status"],
        report["checks_total"] - report["checks_failed"],
        report["checks_total"],
        report["tolerance_rupees"],
        report["engine"],
    ))
    print("Wrote %s" % args.out)

    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
