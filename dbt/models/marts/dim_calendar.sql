with bounds as (

    select
        min(order_date) as start_date,
        max(order_date) as end_date
    from {{ ref('stg_orders') }}

),

spine as (

    select generate_series(start_date, end_date, interval '1 day')::date as date_day
    from bounds

),

final as (

    select
        date_day,
        extract(year from date_day)::int as year,
        extract(quarter from date_day)::int as quarter,
        extract(month from date_day)::int as month,
        trim(to_char(date_day, 'Month')) as month_name,
        date_trunc('month', date_day)::date as month_start,
        extract(day from date_day)::int as day_of_month,
        extract(isodow from date_day)::int as iso_day_of_week,
        trim(to_char(date_day, 'Day')) as day_name,
        extract(isodow from date_day) in (6, 7) as is_weekend

    from spine

)

select * from final
