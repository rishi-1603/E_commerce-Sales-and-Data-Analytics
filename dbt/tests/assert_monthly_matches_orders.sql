-- The monthly mart must add up to the order fact table, to the paisa.
with mart as (

    select
        sum(revenue) as revenue,
        sum(gross_margin) as gross_margin
    from {{ ref('mart_monthly_revenue') }}

),

orders as (

    select
        sum(order_revenue) as revenue,
        sum(order_margin) as gross_margin
    from {{ ref('fct_orders') }}
    where is_revenue_recognized

)

select *
from mart
cross join orders
where abs(mart.revenue - orders.revenue) > 0.01
   or abs(mart.gross_margin - orders.gross_margin) > 0.01
