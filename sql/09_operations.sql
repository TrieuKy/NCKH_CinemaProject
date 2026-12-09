-- Analytical views only; no POS or mutation of facts.
-- Deploy through scripts/setup_operations.py on the isolated clone.
CREATE OR REPLACE VIEW cinema_dw.vw_ops_product_catalog AS
WITH mapping(product_id,product_group,flavor,product_size,is_premium,base_combo_id,upgrade_amount,campaign,movie_theme) AS (VALUES
    ('POP01', 'POPCORN', 'SWEET', 'SMALL', FALSE, NULL, 0, NULL, NULL),
    ('POP02', 'POPCORN', 'CARAMEL', 'SMALL', FALSE, NULL, 0, NULL, NULL),
    ('POP03', 'POPCORN', 'CHEESE', 'SMALL', FALSE, NULL, 0, NULL, NULL),
    ('POP04', 'POPCORN', 'SWEET', 'LARGE', FALSE, NULL, 0, NULL, NULL),
    ('POP05', 'POPCORN', 'CARAMEL', 'LARGE', FALSE, NULL, 0, NULL, NULL),
    ('POP06', 'POPCORN', 'CHEESE', 'LARGE', FALSE, NULL, 0, NULL, NULL),
    ('POP07', 'POPCORN', 'MIX', NULL, FALSE, NULL, 0, NULL, NULL),
    ('DRK01', 'DRINK', NULL, 'SMALL', FALSE, NULL, 0, NULL, NULL),
    ('DRK02', 'DRINK', NULL, 'LARGE', FALSE, NULL, 0, NULL, NULL),
    ('DRK03', 'DRINK', NULL, NULL, FALSE, NULL, 0, NULL, NULL),
    ('SNK01', 'SNACK', NULL, NULL, FALSE, NULL, 0, NULL, NULL),
    ('MY01', 'MY_COMBO', 'SWEET', NULL, FALSE, 'MY01', 0, NULL, NULL),
    ('MY02', 'MY_COMBO', 'CHEESE', NULL, FALSE, 'MY01', 10000, NULL, NULL),
    ('MY03', 'MY_COMBO', 'MIX', NULL, FALSE, 'MY01', 19000, NULL, NULL),
    ('CGV01', 'CGV_COMBO', 'SWEET', NULL, FALSE, 'CGV01', 0, NULL, NULL),
    ('CGV02', 'CGV_COMBO', 'CHEESE', NULL, FALSE, 'CGV01', 10000, NULL, NULL),
    ('CGV03', 'CGV_COMBO', 'MIX', NULL, FALSE, 'CGV01', 19000, NULL, NULL),
    ('PMY01', 'MY_COMBO', 'SWEET', NULL, TRUE, 'PMY01', 0, NULL, NULL),
    ('PMY02', 'MY_COMBO', 'CHEESE', NULL, TRUE, 'PMY01', 10000, NULL, NULL),
    ('PMY03', 'MY_COMBO', 'MIX', NULL, TRUE, 'PMY01', 19000, NULL, NULL),
    ('PCGV01', 'CGV_COMBO', 'SWEET', NULL, TRUE, 'PCGV01', 0, NULL, NULL),
    ('PCGV02', 'CGV_COMBO', 'CHEESE', NULL, TRUE, 'PCGV01', 10000, NULL, NULL),
    ('PCGV03', 'CGV_COMBO', 'MIX', NULL, TRUE, 'PCGV01', 19000, NULL, NULL),
    ('MKT01', 'MKT_COMBO', 'SWEET', NULL, FALSE, NULL, 0, 'T12', NULL),
    ('MKT02', 'MKT_COMBO', 'SWEET', NULL, FALSE, NULL, 0, 'CHRISTMAS', NULL),
    ('MOV01', 'MOVIE_COMBO', 'SWEET', NULL, FALSE, NULL, 0, NULL, 'Avengers'),
    ('MOV02', 'MOVIE_COMBO', 'SWEET', NULL, FALSE, NULL, 0, NULL, 'Moana')
)
SELECT p.*, COALESCE(m.product_group, CASE WHEN p.product_id IN ('P01','P02','P03','P04','P05','P06','P07','P08') THEN 'LEGACY' ELSE 'UNKNOWN' END) AS product_group,
       m.flavor,m.product_size,m.is_premium,m.base_combo_id,m.upgrade_amount,m.campaign,m.movie_theme,
       m.product_id IS NOT NULL AS is_v2
FROM cinema_dw.dim_product p LEFT JOIN mapping m USING(product_id);

-- Clean matched lines only. Context must agree with the linked ticket.
CREATE OR REPLACE VIEW cinema_dw.vw_ops_fnb_line AS
SELECT f.*, p.product_id,p.product_name,p.product_group,p.is_combo,p.flavor,p.is_premium,p.base_combo_id,p.upgrade_amount,p.is_v2
FROM cinema_dw.fact_fnb f JOIN cinema_dw.fact_ticket t USING(txn_id)
JOIN cinema_dw.vw_ops_product_catalog p USING(product_key)
WHERE f.is_anomaly=0 AND t.is_anomaly=0 AND t.qty>0 AND f.qty>0
  AND f.date_key=t.date_key AND f.time_key=t.time_key AND f.cinema_key=t.cinema_key
  AND f.customer_key=t.customer_key AND f.channel_key=t.channel_key;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_fnb_invoice AS
SELECT date_key,cinema_key,time_key,txn_id,
       SUM(line_amount) AS fnb_revenue, COUNT(*) AS clean_lines,
       BOOL_OR(is_combo) AS has_combo, BOOL_OR(NOT is_combo) AS has_single,
       BOOL_OR(COALESCE(is_premium,FALSE)) AS has_premium,
       BOOL_OR(base_combo_id IS NOT NULL) AS has_standard_combo,
       BOOL_OR(COALESCE(upgrade_amount,0)>0) AS has_upgrade,
       SUM(qty) FILTER (WHERE base_combo_id IS NOT NULL) AS eligible_combo_units,
       SUM(qty) FILTER (WHERE upgrade_amount>0) AS upgraded_combo_units,
       COALESCE(SUM(qty::numeric*upgrade_amount) FILTER (WHERE upgrade_amount>0),0) AS reference_upgrade_revenue
FROM cinema_dw.vw_ops_fnb_line GROUP BY date_key,cinema_key,time_key,txn_id;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_daily_kpi AS
WITH t AS (
 SELECT date_key,cinema_key,COUNT(*) AS ticket_transactions_raw,
 COUNT(*) FILTER (WHERE is_anomaly=1) AS ticket_anomaly_transactions,
 COUNT(*) FILTER (WHERE is_anomaly=0 AND qty>0) AS ticket_transactions_clean,
 COALESCE(SUM(qty) FILTER (WHERE is_anomaly=0 AND qty>0),0) AS admits_proxy,
 COALESCE(SUM(net_amount) FILTER (WHERE is_anomaly=0 AND qty>0),0) AS ticket_revenue_clean
 FROM cinema_dw.fact_ticket GROUP BY 1,2
), f AS (
 SELECT date_key,cinema_key, COUNT(*) AS fnb_invoices,
 SUM(fnb_revenue) AS fnb_revenue_clean,
 COUNT(*) FILTER (WHERE has_combo) AS combo_invoices,
 COUNT(*) FILTER (WHERE has_standard_combo) AS standard_combo_invoices,
 COUNT(*) FILTER (WHERE has_premium) AS premium_invoices,
 COUNT(*) FILTER (WHERE has_combo AND has_single) AS addon_invoices,
 SUM(eligible_combo_units) AS eligible_combo_units,
 SUM(upgraded_combo_units) AS upgraded_combo_units,
 SUM(reference_upgrade_revenue) AS reference_upgrade_revenue
 FROM cinema_dw.vw_ops_fnb_invoice GROUP BY 1,2
), raw_f AS (
 SELECT date_key,cinema_key,COUNT(*) AS fnb_lines_raw,COUNT(*) FILTER (WHERE is_anomaly=1) AS fnb_anomaly_lines
 FROM cinema_dw.fact_fnb GROUP BY 1,2
)
SELECT t.*,d.full_date,c.cinema_id,c.cinema_name,
 COALESCE(f.fnb_invoices,0) AS fnb_invoices,COALESCE(f.fnb_revenue_clean,0) AS fnb_revenue_clean,
 COALESCE(f.combo_invoices,0) AS combo_invoices,COALESCE(f.standard_combo_invoices,0) AS standard_combo_invoices,
 COALESCE(f.premium_invoices,0) AS premium_invoices,COALESCE(f.addon_invoices,0) AS addon_invoices,
 COALESCE(f.eligible_combo_units,0) AS eligible_combo_units,COALESCE(f.upgraded_combo_units,0) AS upgraded_combo_units,
 COALESCE(f.reference_upgrade_revenue,0) AS reference_upgrade_revenue,
 COALESCE(raw_f.fnb_lines_raw,0) AS fnb_lines_raw,COALESCE(raw_f.fnb_anomaly_lines,0) AS fnb_anomaly_lines,
 COALESCE(f.fnb_revenue_clean,0)::numeric/NULLIF(t.admits_proxy,0) AS spp_proxy,
 COALESCE(f.fnb_revenue_clean,0)::numeric/NULLIF(t.ticket_transactions_clean,0) AS spt,
 t.ticket_revenue_clean::numeric/NULLIF(t.admits_proxy,0) AS atp,
 COALESCE(f.fnb_invoices,0)::numeric/NULLIF(t.ticket_transactions_clean,0) AS attach_rate,
 COALESCE(f.fnb_revenue_clean,0)::numeric/NULLIF(f.fnb_invoices,0) AS average_basket,
 COALESCE(f.combo_invoices,0)::numeric/NULLIF(f.fnb_invoices,0) AS combo_penetration,
 COALESCE(f.premium_invoices,0)::numeric/NULLIF(f.standard_combo_invoices,0) AS premium_rate,
 COALESCE(f.upgraded_combo_units,0)::numeric/NULLIF(f.eligible_combo_units,0) AS flavor_upgrade_rate,
 COALESCE(f.addon_invoices,0)::numeric/NULLIF(f.combo_invoices,0) AS addon_rate
FROM t JOIN cinema_dw.dim_date d USING(date_key) JOIN cinema_dw.dim_cinema c USING(cinema_key)
LEFT JOIN f USING(date_key,cinema_key) LEFT JOIN raw_f USING(date_key,cinema_key);

CREATE OR REPLACE VIEW cinema_dw.vw_ops_product_mix AS
SELECT date_key,cinema_key,product_id,product_name,product_group,is_combo,
 COUNT(DISTINCT txn_id) AS invoices,SUM(qty) AS units,SUM(line_amount) AS revenue
FROM cinema_dw.vw_ops_fnb_line GROUP BY 1,2,3,4,5,6;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_combo_mix AS
SELECT date_key,cinema_key,product_group,COUNT(DISTINCT txn_id) AS combo_invoices,
 SUM(qty) AS combo_units,SUM(line_amount) AS revenue
FROM cinema_dw.vw_ops_fnb_line WHERE is_combo GROUP BY 1,2,3;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_flavor_analysis AS
SELECT date_key,cinema_key,product_group,flavor,
 COUNT(DISTINCT txn_id) AS invoices,SUM(qty) AS units,
 COALESCE(SUM(qty) FILTER (WHERE base_combo_id IS NOT NULL),0) AS eligible_units,
 COALESCE(SUM(qty) FILTER (WHERE upgrade_amount>0),0) AS upgraded_units
FROM cinema_dw.vw_ops_fnb_line WHERE flavor IS NOT NULL GROUP BY 1,2,3,4;

CREATE OR REPLACE VIEW cinema_dw.vw_ops_addon_analysis AS
SELECT l.date_key,l.cinema_key,l.product_id,l.product_name,
 COUNT(DISTINCT l.txn_id) AS addon_invoices,SUM(l.qty) AS addon_units,SUM(l.line_amount) AS addon_revenue
FROM cinema_dw.vw_ops_fnb_line l JOIN cinema_dw.vw_ops_fnb_invoice i USING(date_key,cinema_key,time_key,txn_id)
WHERE i.has_combo AND NOT l.is_combo GROUP BY 1,2,3,4;
