# Order health: returns and cancellations

Source: `data/raw/orders.csv` (order grain) and `data/raw/order_items.csv` (line grain).
The processed file keeps only Delivered and Processing orders, so it cannot be used here.

## Order outcomes

| Status | Orders |
|---|---|
| Delivered | 9,312 |
| Returned | 1,223 |
| Cancelled | 844 |
| Processing | 621 |
| **Placed** | **12,000** |

## Return rate depends on the denominator

| Measure | Calculation | Rate |
|---|---|---|
| Returned / placed | 1,223 / 12,000 | 10.19% |
| Returned / (delivered + returned) | 1,223 / 10,535 | 11.61% |
| Cancelled / placed | 844 / 12,000 | 7.03% |

The first answers *how much of everything we sold came back*. The second
answers *how much of what was delivered or returned came back*, leaving out
both cancelled orders and orders still in flight. Quoting one as "the" return
rate without saying which is the usual way this number gets misused.

## Basket value

| Status | Orders | Pre-refund order value | Mean basket |
|---|---|---|---|
| Returned | 1,223 | 7,234,984.25 | 5,915.77 |
| Cancelled | 844 | 4,970,494.63 | 5,889.21 |

These are pre-refund order values after discount, not realized losses. A
returned item can be resold and its cost recovered, so booking the full
basket as lost overstates the damage. If `shipping_cost` is carrier spend,
that is the clearest cost that does not come back; if it is what the
customer pays, a return refunds it and the assumption is wrong.

## Shipping must not be multiplied by line count

Orders average 2.12 line items. Shipping is charged once
per order, so summing `shipping_cost` after joining to `order_items` counts it
once per item:

| Scope | Order grain (correct) | Line grain (wrong) | Inflation |
|---|---|---|---|
| All orders | 90,017.74 | 190,651.53 | 2.12x |
| Returned | 9,280.21 | 19,327.05 | 2.08x |
| Cancelled | 6,349.52 | 13,563.09 | 2.14x |

Cancelled orders never shipped. Their row is included only so the arithmetic
is complete, not to claim a cost was incurred.

Rule: aggregate `shipping_cost` from the order table before any join.
