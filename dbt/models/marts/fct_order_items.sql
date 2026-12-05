with items as (

    select * from {{ ref('stg_order_items') }}

),

orders as (

    select * from {{ ref('stg_orders') }}

),

final as (

    select
        i.item_id,
        i.order_id,
        o.customer_id,
        o.order_date,
        i.product_id,
        o.status,
        o.is_revenue_recognized,
        i.quantity,
        i.unit_price,
        i.discount_pct,
        i.line_total,
        i.cost_total,
        i.gross_margin

    from items i
    inner join orders o using (order_id)

)

select * from final
