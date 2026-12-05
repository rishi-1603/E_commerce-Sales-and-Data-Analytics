with customers as (

    select * from {{ ref('stg_customers') }}

),

final as (

    select
        customer_id,
        first_name || ' ' || last_name as full_name,
        email,
        region,
        segment,
        acquisition_channel,
        registration_date,
        date_trunc('month', registration_date)::date as cohort_month,
        age,
        gender

    from customers

)

select * from final
