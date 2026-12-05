-- The dbt layer must reproduce the revenue definition used everywhere else:
-- delivered + processing orders, 9,933 of them, ₹59,283,619.32 revenue and
-- ₹31,997,341.64 gross profit. A drift of one paisa fails the build.
with totals as (

    select
        count(*) as orders,
        sum(order_revenue) as revenue,
        sum(order_margin) as gross_margin
    from {{ ref('fct_orders') }}
    where is_revenue_recognized

)

select *
from totals
where orders <> 9933
   or abs(revenue - 59283619.32) > 0.01
   or abs(gross_margin - 31997341.64) > 0.01
