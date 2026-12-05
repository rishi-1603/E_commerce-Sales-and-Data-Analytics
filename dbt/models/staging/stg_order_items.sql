with source as (

    select * from {{ source('raw', 'order_items') }}

),

renamed as (

    select
        item_id,
        order_id,
        product_id,
        cast(quantity as integer) as quantity,
        cast(unit_price as numeric(10, 2)) as unit_price,
        cast(discount_pct as numeric(5, 4)) as discount_pct,
        cast(final_price as numeric(10, 2)) as final_price,
        cast(line_total as numeric(12, 2)) as line_total,
        cast(cost_total as numeric(12, 2)) as cost_total,
        cast(line_total as numeric(12, 2))
            - cast(cost_total as numeric(12, 2)) as gross_margin

    from source

)

select * from renamed
