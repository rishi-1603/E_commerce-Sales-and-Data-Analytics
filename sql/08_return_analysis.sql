-- ============================================================
--  08_return_analysis.sql
--  E-Commerce Analytics — Returns, Cancellations & Leakage
--
--  Revenue that never becomes revenue. Returns reverse revenue
--  and add operational cost — this file quantifies both.
--
--  CAVEAT (honesty): on this synthetic dataset, order status is
--  assigned randomly and independently of products, discounts
--  and channels. Any "driver" of returns found here is noise.
--  The queries demonstrate the method; a real dataset would
--  yield real drivers. Correlation ≠ causation either way.
--
--  TWO RULES THIS FILE FOLLOWS
--
--  1. State the denominator. "Returned / placed" and
--     "returned / (delivered + returned)" answer different
--     questions and give different numbers (10.19% vs 11.61%
--     on this data). Both are reported, never one as "the" rate.
--
--  2. Shipping is charged once per order. Aggregate
--     orders.shipping_cost before joining to order_items, or it
--     is counted once per line item (~2.1x here). Query 2b shows
--     both figures side by side.
--
--  Returned baskets are pre-refund order value after discount, not
--  realized loss: goods can be resold and item cost recovered.
--  shipping_cost is read here as carrier spend. If it is what the
--  customer pays, a return refunds it and that reading is wrong.
-- ============================================================

-- ── 1. Overall return & cancellation rates ────────────────
-- Business Question: How much of what we sell comes back?
-- Why It Matters:   Returns reverse revenue AND add logistics
--                   cost, so both the rate and the cash matter.
-- Key Insight:      Two return rates on purpose. The first is
--                   share of everything placed; the second is
--                   share of orders that were delivered or
--                   returned, leaving out cancelled and
--                   in-flight orders.
SELECT
    COUNT(*)                                            AS all_orders,
    COUNT(*) FILTER (WHERE status = 'Returned')         AS returned_orders,
    COUNT(*) FILTER (WHERE status = 'Delivered')        AS delivered_orders,
    ROUND(COUNT(*) FILTER (WHERE status = 'Returned') * 100.0
          / NULLIF(COUNT(*), 0), 2)                     AS returned_over_placed_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'Returned') * 100.0
          / NULLIF(COUNT(*) FILTER (WHERE status IN ('Delivered', 'Returned')), 0), 2)
                                                        AS returned_over_resolved_pct,
    COUNT(*) FILTER (WHERE status = 'Cancelled')        AS cancelled_orders,
    ROUND(COUNT(*) FILTER (WHERE status = 'Cancelled') * 100.0
          / NULLIF(COUNT(*), 0), 2)                     AS cancelled_over_placed_pct
FROM orders;

-- ── 2. Value of returned and cancelled baskets ────────────
-- Business Question: What is the ₹ size of returned baskets?
-- Why It Matters:   Rates alone hide scale — the money value
--                   lands this on the P&L agenda.
-- Key Insight:      Pre-refund order value after discount, at one
--                   row per order. This is not a realized loss:
--                   returned goods can be resold and item cost
--                   recovered. Every order has at least one line
--                   today; a zero-line order would drop out here.
SELECT
    o.status,
    COUNT(*)                        AS orders,
    ROUND(SUM(oi.line_total), 2)    AS gross_basket_value,
    ROUND(AVG(oi.line_total), 2)    AS mean_basket_value
FROM orders o
JOIN (
    SELECT order_id, SUM(line_total) AS line_total
    FROM order_items
    GROUP BY order_id
) oi ON o.order_id = oi.order_id
WHERE o.status IN ('Returned', 'Cancelled')
GROUP BY o.status
ORDER BY gross_basket_value DESC;

-- ── 2b. Shipping grain check ──────────────────────────────
-- Business Question: How much shipping sits on returned and
--                   cancelled orders, and how far off is the
--                   line-grain figure?
-- Why It Matters:   Shipping is billed once per order. Summing
--                   it after joining to line items counts it
--                   once per item — a ~2.1x overstatement here.
-- Key Insight:      The ratio is the shipping-weighted mean line
--                   count, not the unweighted avg_lines_per_order
--                   printed beside it (2.08x vs 2.07x on Returned).
--                   Use the first column. Cancelled orders never
--                   shipped; their row is present so the arithmetic
--                   is complete, not to claim a cost was incurred.
SELECT
    o.status,
    COUNT(*)                                 AS orders,
    ROUND(AVG(l.lines), 2)                   AS avg_lines_per_order,
    ROUND(SUM(o.shipping_cost), 2)           AS shipping_correct,
    ROUND(SUM(o.shipping_cost * l.lines), 2) AS shipping_if_multiplied,
    ROUND(SUM(o.shipping_cost * l.lines)
          / NULLIF(SUM(o.shipping_cost), 0), 2) AS inflation_factor
FROM orders o
JOIN (
    SELECT order_id, COUNT(*) AS lines
    FROM order_items
    GROUP BY order_id
) l ON o.order_id = l.order_id
WHERE o.status IN ('Returned', 'Cancelled')
GROUP BY o.status
ORDER BY shipping_correct DESC;

-- ── 3. Return rate by category ────────────────────────────
-- Business Question: Do some categories come back more than others?
-- Why It Matters:   High-return categories need different sizing
--                   guides, packaging or return policies.
-- Key Insight:      Return share per category on a placed basis —
--                   comparable to 10.19%, not 11.61%. Denominator
--                   is orders containing an item from that category,
--                   not all orders: a multi-category basket is
--                   counted in each category it touches.
SELECT
    p.category,
    COUNT(DISTINCT o.order_id)                                   AS total_orders,
    COUNT(DISTINCT CASE WHEN o.status = 'Returned' THEN o.order_id END) AS returned_orders,
    ROUND(COUNT(DISTINCT CASE WHEN o.status = 'Returned' THEN o.order_id END) * 100.0
          / NULLIF(COUNT(DISTINCT o.order_id), 0), 2)            AS returned_over_category_orders_pct
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p     ON oi.product_id = p.product_id
GROUP BY p.category
ORDER BY returned_over_category_orders_pct DESC;

-- ── 4. Return rate by discount band ───────────────────────
-- Business Question: Are discounted orders returned more often?
-- Why It Matters:   If discount-driven impulse buys return at a
--                   higher rate, discounting is even more
--                   expensive than it looks.
-- Key Insight:      Return rate per discount band. (Synthetic
--                   data: expect no real relationship — see the
--                   caveat at the top of this file. The Python
--                   chi-square test in reports/statistical_analysis.md
--                   tests this formally and finds no significant
--                   association.)
-- discount_pct is stored as a fraction (0.05, not 5), so the
-- bands compare against fractions. Whole-number thresholds put
-- every discounted order in the first band.
SELECT
    CASE
        WHEN o.discount_pct = 0     THEN '0% (none)'
        WHEN o.discount_pct <= 0.05 THEN '1-5%'
        WHEN o.discount_pct <= 0.10 THEN '6-10%'
        WHEN o.discount_pct <= 0.15 THEN '11-15%'
        WHEN o.discount_pct <= 0.20 THEN '16-20%'
        ELSE 'over 20%'
    END AS discount_band,
    COUNT(DISTINCT o.order_id)                                   AS orders,
    COUNT(DISTINCT CASE WHEN o.status = 'Returned' THEN o.order_id END) AS returns,
    ROUND(COUNT(DISTINCT CASE WHEN o.status = 'Returned' THEN o.order_id END) * 100.0
          / NULLIF(COUNT(DISTINCT o.order_id), 0), 2)            AS returned_over_band_orders_pct
FROM orders o
GROUP BY 1
ORDER BY MIN(o.discount_pct);

-- ── 5. Products appearing in returned baskets ─────────────
-- Business Question: Which SKUs appear in returned orders?
-- Why It Matters:   On this dataset returns are order-level, so every
--                   product in a returned order is counted as returned —
--                   a returned basket, not an item-level return.
-- Key Insight:      Products ranked by returned-basket volume/value.
--                   (Not genuine per-SKU return rates; the source has no
--                   item-level return records.)
SELECT
    p.product_id, p.product_name, p.category,
    COUNT(DISTINCT o.order_id) AS returned_orders,
    ROUND(SUM(oi.line_total), 2) AS returned_value
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p     ON oi.product_id = p.product_id
WHERE o.status = 'Returned'
GROUP BY 1, 2, 3
ORDER BY returned_orders DESC
LIMIT 15;

-- ── 6. Repeat returners (possible abuse) ──────────────────
-- Business Question: Do a few customers account for many returns?
-- Why It Matters:   Serial returners are a policy (and sometimes
--                   fraud) problem — a watchlist is standard
--                   practice in e-commerce operations.
-- Key Insight:      Customers with multiple returned orders,
--                   ranked — the exception-review list.
WITH customer_returns AS (
    SELECT customer_id,
           COUNT(DISTINCT CASE WHEN status = 'Returned' THEN order_id END) AS returned_orders
    FROM orders
    GROUP BY customer_id
)
SELECT
    cr.customer_id,
    c.first_name || ' ' || c.last_name AS customer_name,
    c.segment, c.region,
    cr.returned_orders
FROM customer_returns cr
JOIN customers c ON cr.customer_id = c.customer_id
WHERE cr.returned_orders >= 2
ORDER BY cr.returned_orders DESC, cr.customer_id
LIMIT 25;
