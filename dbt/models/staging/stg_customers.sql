with source as (

    select * from {{ source('raw', 'customers') }}

),

renamed as (

    select
        customer_id,
        trim(first_name) as first_name,
        trim(last_name) as last_name,
        lower(trim(email)) as email,
        region,
        segment,
        acquisition_channel,
        cast(registration_date as date) as registration_date,
        cast(age as integer) as age,
        gender

    from source

)

select * from renamed
