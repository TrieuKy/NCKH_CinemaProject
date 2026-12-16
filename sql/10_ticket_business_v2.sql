-- Versioned V2 business-semantics views (Task H).
-- Preserves original V1 views (vw_daily_kpi, vw_showtime_occupancy, vw_fnb_attach, vw_anomaly_showtime)
-- and legacy vw_ops_daily_kpi for scientific reproducibility.
-- Deploy ONLY on the isolated V2 database (cinema_dw_migration_test).

CREATE OR REPLACE VIEW cinema_dw.vw_ops_fnb_line_v2 AS
SELECT
    f.*,
    p.product_id,
    p.product_name,
    p.product_group,
    p.is_combo,
    p.flavor,
    p.is_premium,
    p.base_combo_id,
    p.upgrade_amount,
    p.is_v2
FROM cinema_dw.fact_fnb f
JOIN cinema_dw.fact_ticket t USING (txn_id)
JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
JOIN cinema_dw.vw_ops_product_catalog p USING (product_key)
WHERE f.is_anomaly = 0
  AND f.qty > 0
  AND t.qty > 0
  AND t.list_price >= 0
  AND t.net_amount >= 0
  AND t.qty <= r.capacity
  AND NOT (t.anomaly_type = 'revenue_mismatch' AND t.net_amount > (t.list_price * t.qty + 100))
  AND f.date_key = t.date_key
  AND f.time_key = t.time_key
  AND f.cinema_key = t.cinema_key
  AND f.customer_key = t.customer_key
  AND f.channel_key = t.channel_key;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_fnb_invoice_v2 AS
SELECT
    date_key,
    cinema_key,
    time_key,
    txn_id,
    SUM(line_amount) AS fnb_revenue,
    COUNT(*) AS valid_lines,
    BOOL_OR(is_combo) AS has_combo,
    BOOL_OR(NOT is_combo) AS has_single,
    BOOL_OR(COALESCE(is_premium, FALSE)) AS has_premium,
    BOOL_OR(base_combo_id IS NOT NULL) AS has_standard_combo,
    BOOL_OR(COALESCE(upgrade_amount, 0) > 0) AS has_upgrade,
    SUM(qty) FILTER (WHERE base_combo_id IS NOT NULL) AS eligible_combo_units,
    SUM(qty) FILTER (WHERE upgrade_amount > 0) AS upgraded_combo_units,
    COALESCE(SUM(qty::numeric * upgrade_amount) FILTER (WHERE upgrade_amount > 0), 0) AS reference_upgrade_revenue
FROM cinema_dw.vw_ops_fnb_line_v2
GROUP BY date_key, cinema_key, time_key, txn_id;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_daily_kpi_v2 AS
WITH ticket_classified AS (
    SELECT
        t.date_key,
        t.cinema_key,
        t.qty,
        t.net_amount,
        t.is_anomaly,
        t.anomaly_type,
        (
            t.qty <= 0
            OR t.list_price < 0
            OR t.net_amount < 0
            OR t.qty > r.capacity
            OR (t.anomaly_type = 'revenue_mismatch' AND t.net_amount > (t.list_price * t.qty + 100))
        ) AS is_confirmed_error,
        (
            (t.anomaly_type = 'price_zero' OR (t.net_amount = 0 AND t.list_price > 0))
            AND NOT (
                COALESCE(p.discount_rate, 0) >= 0.9999
                AND t.discount_amount >= (t.list_price * t.qty - 100)
                AND NULLIF(TRIM(COALESCE(p.discount_name, '')), '') IS NOT NULL
            )
            AND NOT (t.list_price * t.qty > 0 AND t.discount_amount >= (t.list_price * t.qty - 100))
        ) AS is_unverified_zero,
        (
            t.anomaly_type = 'qty_spike'
            AND t.qty > 0
            AND t.qty <= r.capacity
        ) AS is_group_review,
        (
            t.anomaly_type = 'revenue_mismatch'
            AND t.net_amount <= (t.list_price * t.qty + 100)
            AND ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > 100
        ) AS is_rev_diff_review
    FROM cinema_dw.fact_ticket t
    JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
    LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
),
t AS (
    SELECT
        date_key,
        cinema_key,
        COUNT(*) FILTER (WHERE qty > 0) AS recorded_ticket_txns,
        COALESCE(SUM(qty) FILTER (WHERE qty > 0), 0) AS recorded_tickets,
        COALESCE(SUM(qty) FILTER (WHERE qty > 0 AND net_amount > 0), 0) AS paid_tickets,
        COALESCE(SUM(qty) FILTER (WHERE qty > 0 AND net_amount = 0), 0) AS zero_price_tickets,
        COUNT(*) FILTER (WHERE NOT is_confirmed_error) AS eligible_ticket_txns,
        COALESCE(SUM(qty) FILTER (WHERE NOT is_confirmed_error), 0) AS eligible_tickets,
        COALESCE(SUM(net_amount) FILTER (WHERE NOT is_confirmed_error), 0) AS net_ticket_revenue,
        COUNT(*) FILTER (WHERE is_confirmed_error) AS confirmed_error_ticket_txns,
        COUNT(*) FILTER (WHERE is_unverified_zero OR is_group_review OR is_rev_diff_review) AS needs_review_ticket_txns,
        COUNT(*) FILTER (WHERE is_confirmed_error OR is_unverified_zero OR is_group_review OR is_rev_diff_review) AS ticket_review_txns
    FROM ticket_classified
    GROUP BY date_key, cinema_key
),
f AS (
    SELECT
        date_key,
        cinema_key,
        COUNT(*) AS fnb_invoices,
        SUM(fnb_revenue) AS fnb_revenue_net,
        COUNT(*) FILTER (WHERE has_combo) AS combo_invoices,
        COUNT(*) FILTER (WHERE has_standard_combo) AS standard_combo_invoices,
        COUNT(*) FILTER (WHERE has_premium) AS premium_invoices,
        COUNT(*) FILTER (WHERE has_combo AND has_single) AS addon_invoices,
        SUM(eligible_combo_units) AS eligible_combo_units,
        SUM(upgraded_combo_units) AS upgraded_combo_units,
        SUM(reference_upgrade_revenue) AS reference_upgrade_revenue
    FROM cinema_dw.vw_ops_fnb_invoice_v2
    GROUP BY date_key, cinema_key
),
raw_f AS (
    SELECT
        date_key,
        cinema_key,
        COUNT(*) AS fnb_lines_raw,
        COUNT(*) FILTER (WHERE is_anomaly = 1) AS fnb_anomaly_lines
    FROM cinema_dw.fact_fnb
    GROUP BY date_key, cinema_key
)
SELECT
    t.date_key,
    t.cinema_key,
    d.full_date,
    c.cinema_id,
    c.cinema_name,
    t.recorded_ticket_txns,
    t.recorded_tickets,
    t.paid_tickets,
    t.zero_price_tickets,
    t.eligible_ticket_txns,
    t.eligible_tickets,
    t.net_ticket_revenue,
    t.confirmed_error_ticket_txns,
    t.needs_review_ticket_txns,
    t.ticket_review_txns,
    -- Compatibility columns for core.operations.aggregate_kpis and downstream adapters
    t.recorded_ticket_txns AS ticket_transactions_raw,
    t.ticket_review_txns AS ticket_anomaly_transactions,
    t.eligible_ticket_txns AS ticket_transactions_clean,
    t.eligible_tickets AS admits_proxy,
    t.net_ticket_revenue AS ticket_revenue_clean,
    COALESCE(f.fnb_invoices, 0) AS fnb_invoices,
    COALESCE(f.fnb_revenue_net, 0) AS fnb_revenue_net,
    COALESCE(f.fnb_revenue_net, 0) AS fnb_revenue_clean,
    COALESCE(f.combo_invoices, 0) AS combo_invoices,
    COALESCE(f.standard_combo_invoices, 0) AS standard_combo_invoices,
    COALESCE(f.premium_invoices, 0) AS premium_invoices,
    COALESCE(f.addon_invoices, 0) AS addon_invoices,
    COALESCE(f.eligible_combo_units, 0) AS eligible_combo_units,
    COALESCE(f.upgraded_combo_units, 0) AS upgraded_combo_units,
    COALESCE(f.reference_upgrade_revenue, 0) AS reference_upgrade_revenue,
    COALESCE(raw_f.fnb_lines_raw, 0) AS fnb_lines_raw,
    COALESCE(raw_f.fnb_anomaly_lines, 0) AS fnb_anomaly_lines,
    COALESCE(f.fnb_revenue_net, 0)::numeric / NULLIF(t.eligible_tickets, 0) AS spp_proxy,
    COALESCE(f.fnb_revenue_net, 0)::numeric / NULLIF(t.eligible_ticket_txns, 0) AS spt,
    t.net_ticket_revenue::numeric / NULLIF(t.eligible_tickets, 0) AS atp,
    COALESCE(f.fnb_invoices, 0)::numeric / NULLIF(t.eligible_ticket_txns, 0) AS attach_rate,
    COALESCE(f.fnb_revenue_net, 0)::numeric / NULLIF(f.fnb_invoices, 0) AS average_basket,
    COALESCE(f.combo_invoices, 0)::numeric / NULLIF(f.fnb_invoices, 0) AS combo_penetration,
    COALESCE(f.premium_invoices, 0)::numeric / NULLIF(f.standard_combo_invoices, 0) AS premium_rate,
    COALESCE(f.upgraded_combo_units, 0)::numeric / NULLIF(f.eligible_combo_units, 0) AS flavor_upgrade_rate,
    COALESCE(f.addon_invoices, 0)::numeric / NULLIF(f.combo_invoices, 0) AS addon_rate
FROM t
JOIN cinema_dw.dim_date d USING (date_key)
JOIN cinema_dw.dim_cinema c USING (cinema_key)
LEFT JOIN f USING (date_key, cinema_key)
LEFT JOIN raw_f USING (date_key, cinema_key);

CREATE OR REPLACE VIEW cinema_dw.vw_ops_product_mix_v2 AS
SELECT
    date_key,
    cinema_key,
    product_id,
    product_name,
    product_group,
    is_combo,
    COUNT(DISTINCT txn_id) AS invoices,
    SUM(qty) AS units,
    SUM(line_amount) AS revenue
FROM cinema_dw.vw_ops_fnb_line_v2
GROUP BY 1, 2, 3, 4, 5, 6;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_combo_mix_v2 AS
SELECT
    date_key,
    cinema_key,
    product_group,
    COUNT(DISTINCT txn_id) AS combo_invoices,
    SUM(qty) AS combo_units,
    SUM(line_amount) AS revenue
FROM cinema_dw.vw_ops_fnb_line_v2
WHERE is_combo
GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_flavor_analysis_v2 AS
SELECT
    date_key,
    cinema_key,
    product_group,
    flavor,
    SUM(qty) AS units,
    COUNT(DISTINCT txn_id) AS invoices
FROM cinema_dw.vw_ops_fnb_line_v2
WHERE flavor IS NOT NULL
GROUP BY 1, 2, 3, 4;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_addon_analysis_v2 AS
SELECT
    l.date_key,
    l.cinema_key,
    l.product_id,
    l.product_name,
    COUNT(DISTINCT l.txn_id) AS addon_invoices,
    SUM(l.qty) AS addon_units
FROM cinema_dw.vw_ops_fnb_line_v2 l
JOIN cinema_dw.vw_ops_fnb_invoice_v2 i USING (date_key, cinema_key, time_key, txn_id)
WHERE i.has_combo AND NOT l.is_combo
GROUP BY 1, 2, 3, 4;
