with products as (

    select * from {{ ref('stg_products') }}

),

final as (

    select
        product_id,
        product_name,
        category,
        subcategory,
        cost_price,
        selling_price,
        selling_price - cost_price as unit_margin,
        round(
            (selling_price - cost_price) / nullif(selling_price, 0) * 100, 2
        ) as margin_pct,
        stock_qty,
        rating,
        launch_date

    from products

)

select * from final
