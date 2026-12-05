# dbt layer

The Python pipeline answers the business questions; this dbt project exists to
prove the same raw CSVs survive a SQL transformation with tests attached. It
covers staging and a small star schema: four dimensions/facts plus a monthly
revenue mart.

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
  models/marts/         # dim_customers, dim_products, dim_calendar,
                        # fct_orders, fct_order_items, mart_monthly_revenue
  tests/                # range checks + revenue reconciliation
```

## Notes

- `stg_orders.is_revenue_recognized` is true for `Delivered` and `Processing`,
  matching the revenue definition in the Python reports (9,933 orders,
  ₹59,283,619.32).
- Two singular tests stop the build if the SQL layer drifts from that
  definition: `assert_revenue_reconciles` checks the order count, revenue and
  gross profit to one paisa, and `assert_monthly_matches_orders` checks the
  monthly mart sums back to the fact table.
- `dbt docs generate` writes the lineage graph to `target/`; the rendered graph
  is committed as `docs/screenshots/dbt_lineage.png`.
- The loader drops and recreates the `raw` tables each run. It is a dev tool,
  not a production ingestion path.
- CI runs the same load and build in a PostgreSQL 17 service container, so the
  tests are verified on every push without needing a local database.
