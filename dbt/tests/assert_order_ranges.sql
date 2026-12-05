-- Order-level discounts and shipping costs must stay in their allowed ranges.
select *
from {{ ref('stg_orders') }}
where discount_pct < 0
   or discount_pct > 1
   or shipping_cost < 0
