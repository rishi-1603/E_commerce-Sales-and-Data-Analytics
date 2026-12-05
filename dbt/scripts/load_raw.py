"""
load_raw.py - put the committed CSVs into the Postgres that dbt reads.
=======================================================================
The dbt models are only useful if they see exactly the data the Python
pipeline sees. This script loads `data/raw/*.csv` into schema `raw`, creating
the database if it does not exist. It drops and recreates the four raw tables
each run, so it is safe to repeat.

Connection is controlled by DBT_* (or standard PG*) environment variables.
Defaults target the throwaway local cluster on port 5433:

    DBT_PGHOST=localhost DBT_PGPORT=5433 DBT_PGUSER=postgres
    DBT_PGPASSWORD=''    DBT_PGDATABASE=ecom

Run:  python dbt/scripts/load_raw.py
"""
import os
import re
from pathlib import Path

import psycopg2

BASE = Path(__file__).resolve().parents[2]
RAW_DIR = BASE / "data" / "raw"

TABLES = {
    "orders": (
        "orders.csv",
        """
        create table raw.orders (
            order_id        text primary key,
            customer_id     text not null,
            order_date      date not null,
            status          text not null,
            payment_method  text not null,
            discount_pct    numeric(5, 4) not null,
            shipping_cost   numeric(10, 2) not null
        )
        """,
    ),
    "order_items": (
        "order_items.csv",
        """
        create table raw.order_items (
            item_id       text primary key,
            order_id      text not null,
            product_id    text not null,
            quantity      integer not null,
            unit_price    numeric(10, 2) not null,
            discount_pct  numeric(5, 4) not null,
            final_price   numeric(10, 2) not null,
            line_total    numeric(12, 2) not null,
            cost_total    numeric(12, 2) not null
        )
        """,
    ),
    "customers": (
        "customers.csv",
        """
        create table raw.customers (
            customer_id          text primary key,
            first_name           text not null,
            last_name            text not null,
            email                text not null,
            region               text not null,
            segment              text not null,
            acquisition_channel  text not null,
            registration_date    date not null,
            age                  integer not null,
            gender               text not null
        )
        """,
    ),
    "products": (
        "products.csv",
        """
        create table raw.products (
            product_id    text primary key,
            product_name  text not null,
            category      text not null,
            subcategory   text not null,
            cost_price    numeric(10, 2) not null,
            selling_price numeric(10, 2) not null,
            stock_qty     integer not null,
            rating        numeric(3, 2) not null,
            launch_date   date not null
        )
        """,
    ),
}


def env(name: str, fallback: str) -> str:
    # DBT_PG* matches profiles.yml; PG* keeps the script usable with libpq vars.
    return os.getenv(f"DBT_PG{name}", os.getenv(f"PG{name}", fallback))


def connect(dbname: str):
    return psycopg2.connect(
        host=env("HOST", "localhost"),
        port=int(env("PORT", "5433")),
        user=env("USER", "postgres"),
        password=env("PASSWORD", ""),
        dbname=dbname,
    )


def ensure_database() -> str:
    target = env("DATABASE", "ecom")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", target):
        raise ValueError(f"unsafe database name: {target!r}")
    admin = connect("postgres")
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute("select 1 from pg_database where datname = %s", (target,))
        if cur.fetchone() is None:
            cur.execute(f'create database "{target}"')
    admin.close()
    return target


def load(target: str) -> dict:
    counts = {}
    with connect(target) as conn, conn.cursor() as cur:
        cur.execute("create schema if not exists raw")
        for table, (filename, ddl) in TABLES.items():
            cur.execute(f"drop table if exists raw.{table} cascade")
            cur.execute(ddl)
            with open(RAW_DIR / filename, newline="", encoding="utf-8") as handle:
                cur.copy_expert(
                    f"copy raw.{table} from stdin with (format csv, header true)",
                    handle,
                )
            cur.execute(f"select count(*) from raw.{table}")
            counts[table] = cur.fetchone()[0]
        conn.commit()
    return counts


def main() -> None:
    target = ensure_database()
    counts = load(target)
    print(f"Loaded into {target}.raw:")
    for table, count in counts.items():
        print(f"  {table:<12} {count:>7,} rows")


if __name__ == "__main__":
    main()
