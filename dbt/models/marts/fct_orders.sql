with orders as (

    select * from {{ ref('stg_orders') }}

),

items as (

    select
        order_id,
        count(*) as line_count,
        sum(quantity) as unit_count,
        sum(line_total) as order_revenue,
        sum(cost_total) as order_cost,
        sum(gross_margin) as order_margin
    from {{ ref('stg_order_items') }}
    group by order_id

),

final as (

    select
        o.order_id,
        o.customer_id,
        o.order_date,
        o.status,
        o.payment_method,
        o.discount_pct,
        o.shipping_cost,
        o.is_revenue_recognized,
        coalesce(i.line_count, 0) as line_count,
        coalesce(i.unit_count, 0) as unit_count,
        coalesce(i.order_revenue, 0)::numeric(12, 2) as order_revenue,
        coalesce(i.order_cost, 0)::numeric(12, 2) as order_cost,
        coalesce(i.order_margin, 0)::numeric(12, 2) as order_margin

    from orders o
    left join items i using (order_id)

)

select * from final
