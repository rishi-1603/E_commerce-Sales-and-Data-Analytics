with source as (

    select * from {{ source('raw', 'orders') }}

),

renamed as (

    select
        order_id,
        customer_id,
        cast(order_date as date) as order_date,
        status,
        payment_method,
        cast(discount_pct as numeric(5, 4)) as discount_pct,
        cast(shipping_cost as numeric(10, 2)) as shipping_cost,
        -- Matches the revenue definition used by the Python pipeline and
        -- reports: delivered and processing orders both count as realised.
        status in ('Delivered', 'Processing') as is_revenue_recognized

    from source

)

select * from renamed
