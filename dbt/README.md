# dbt layer

The Python pipeline answers the business questions; this dbt project exists to
prove the same raw CSVs survive a SQL transformation with tests attached. It is
a staging layer today, with marts following.

It runs against a throwaway local PostgreSQL 17 cluster on **port 5433**, so it
cannot read or write the cluster on 5432 that the rest of the project uses.

## Run it

```bash
py -3.12 -m venv .venv-dbt
.venv-dbt/Scripts/pip install dbt-core==1.12.8 dbt-postgres==1.11.0

# one-time: init a trust-auth cluster on 5433
initdb -D "$TEMP/ecom_pgdata" -A trust -U postgres --encoding=UTF8 --locale=C
pg_ctl -D "$TEMP/ecom_pgdata" -o "-p 5433" -l "$TEMP/ecom_pg.log" start

# load data/raw/*.csv into schema raw
.venv-dbt/Scripts/python dbt/scripts/load_raw.py

cd dbt
../.venv-dbt/Scripts/dbt build --profiles-dir .
```

`dbt build` runs every model and test. A passing run ends with
`Completed successfully` and `PASS=… WARN=0 ERROR=0`.

## Layout

```
dbt/
  dbt_project.yml
  profiles.yml          # env-var driven, no credentials committed
  scripts/load_raw.py   # CSV -> raw schema
  models/staging/       # stg_orders, stg_order_items, stg_customers, stg_products
  tests/                # range checks that generic tests cannot express
```

## Notes

- `stg_orders.is_revenue_recognized` is true for `Delivered` and `Processing`,
  matching the revenue definition in the Python reports (9,933 orders,
  ₹59,283,619.32).
- The loader drops and recreates the `raw` tables each run. It is a dev tool,
  not a production ingestion path.
- CI runs the same load and build in a PostgreSQL 17 service container, so the
  tests are verified on every push without needing a local database.
