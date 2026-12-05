with recognized as (

    select * from {{ ref('fct_orders') }}
    where is_revenue_recognized

),

final as (

    select
        date_trunc('month', order_date)::date as month_start,
        count(*) as orders,
        sum(unit_count) as units,
        sum(order_revenue) as revenue,
        sum(order_cost) as cost,
        sum(order_margin) as gross_margin,
        round(
            sum(order_margin) / nullif(sum(order_revenue), 0) * 100, 2
        ) as margin_pct,
        round(
            sum(order_revenue) / nullif(count(*), 0), 2
        ) as average_order_value

    from recognized
    group by 1

)

select * from final
