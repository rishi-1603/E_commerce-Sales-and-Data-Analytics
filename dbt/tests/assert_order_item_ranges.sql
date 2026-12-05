-- Discounts and money must stay in their allowed ranges.
select *
from {{ ref('stg_order_items') }}
where quantity <= 0
   or unit_price < 0
   or line_total < 0
   or cost_total < 0
   or discount_pct < 0
   or discount_pct > 1
