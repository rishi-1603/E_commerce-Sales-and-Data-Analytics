with source as (

    select * from {{ source('raw', 'products') }}

),

renamed as (

    select
        product_id,
        trim(product_name) as product_name,
        category,
        subcategory,
        cast(cost_price as numeric(10, 2)) as cost_price,
        cast(selling_price as numeric(10, 2)) as selling_price,
        cast(stock_qty as integer) as stock_qty,
        cast(rating as numeric(3, 2)) as rating,
        cast(launch_date as date) as launch_date

    from source

)

select * from renamed
