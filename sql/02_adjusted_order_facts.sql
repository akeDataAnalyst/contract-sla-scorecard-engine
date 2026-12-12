CREATE SCHEMA IF NOT EXISTS fct;

CREATE OR REPLACE TABLE fct.adjusted_order_lines AS
WITH event_agg AS (
    SELECT
        order_line_id,
        STRING_AGG(DISTINCT reason_code, ', ' ORDER BY reason_code) AS reason_codes,
        MAX(reason_code) FILTER (WHERE reason_code IN ('CUSTOMER_CHANGE', 'FORCE_MAJEURE')) AS primary_excluded_code,
        MAX(reason_code) FILTER (WHERE reason_code NOT IN ('CUSTOMER_CHANGE', 'FORCE_MAJEURE')) AS primary_non_excluded_code,
        COALESCE(SUM(event_days), 0) AS total_event_days,
        COALESCE(SUM(CASE WHEN reason_code IN ('CUSTOMER_CHANGE', 'FORCE_MAJEURE') THEN event_days ELSE 0 END), 0) AS excluded_event_days
    FROM stg.events
    GROUP BY order_line_id
),
joined_lines AS (
    SELECT
        ol.order_line_id,
        ol.po_id,
        ol.customer_id,
        ol.part_id,
        pm.part_family,
        ol.supplier_id,
        sup.region AS supplier_region,
        sup.planted_late_supplier,
        ol.part_class,
        pm.planned_lead_time_days,
        pm.repair_cost_usd,
        pm.single_source_flag,
        sh.lane,
        sh.carrier,
        sh.ship_dt,
        sh.arrival_dt,
        COALESCE(sh.freight_cost_usd, 0.0) AS freight_cost_usd,
        rcp.received_dt,
        COALESCE(rcp.qty_received, 0) AS qty_received,
        COALESCE(rcp.quality_ok_flag, TRUE) AS quality_ok_flag,
        ol.qty_ordered,
        ol.ordered_dt,
        ol.promised_dt,
        ol.delivered_dt,
        ol.delivery_month,
        ol.delivery_month_start,
        ol.expedite_flag,
        COALESCE(cr.sla_target, 0.94) AS sla_target,
        COALESCE(cr.grace_days, 1) AS grace_days,
        COALESCE(cr.exclusion_codes, '') AS exclusion_codes,
        COALESCE(ev.reason_codes, 'NONE') AS reason_codes,
        ev.primary_excluded_code,
        COALESCE(ev.primary_non_excluded_code, ev.reason_codes, 'NONE') AS effective_reason_code,
        COALESCE(ev.total_event_days, 0) AS total_event_days,
        COALESCE(ev.excluded_event_days, 0) AS excluded_event_days,
        DATE_DIFF('day', ol.ordered_dt, ol.delivered_dt) AS actual_lead_time_days,
        DATE_DIFF('day', ol.promised_dt, ol.delivered_dt) AS raw_days_late
    FROM stg.order_lines ol
    LEFT JOIN stg.parts_master pm
        ON ol.part_id = pm.part_id
    LEFT JOIN stg.suppliers sup
        ON ol.supplier_id = sup.supplier_id
    LEFT JOIN stg.shipments sh
        ON ol.order_line_id = sh.order_line_id
    LEFT JOIN stg.receipts rcp
        ON ol.order_line_id = rcp.order_line_id
    LEFT JOIN stg.contract_rules cr
        ON ol.customer_id = cr.customer_id
       AND ol.part_class = cr.part_class
    LEFT JOIN event_agg ev
        ON ol.order_line_id = ev.order_line_id
)
SELECT
    *,
    (actual_lead_time_days - planned_lead_time_days) AS lead_time_variance_days,
    (raw_days_late - excluded_event_days) AS adjusted_days_late,
    CASE
        WHEN delivered_dt <= promised_dt THEN 'ON_TIME'
        ELSE 'LATE'
    END AS raw_status,
    CASE
        WHEN primary_excluded_code IS NOT NULL
         AND STRPOS(exclusion_codes, primary_excluded_code) > 0 THEN 'EXCLUDED'
        WHEN delivered_dt <= (promised_dt + (INTERVAL '1 day' * COALESCE(grace_days, 0))) THEN 'ON_TIME'
        ELSE 'LATE'
    END AS adjusted_status,
    CASE
        WHEN primary_excluded_code IS NOT NULL
         AND STRPOS(exclusion_codes, primary_excluded_code) > 0 THEN 1
        ELSE 0
    END AS is_excluded_flag,
    CASE
        WHEN NOT (primary_excluded_code IS NOT NULL AND STRPOS(exclusion_codes, primary_excluded_code) > 0)
         AND delivered_dt <= (promised_dt + (INTERVAL '1 day' * COALESCE(grace_days, 0))) THEN 1
        ELSE 0
    END AS is_adj_on_time_flag,
    CASE
        WHEN NOT (primary_excluded_code IS NOT NULL AND STRPOS(exclusion_codes, primary_excluded_code) > 0)
         AND delivered_dt > (promised_dt + (INTERVAL '1 day' * COALESCE(grace_days, 0))) THEN 1
        ELSE 0
    END AS is_adj_late_flag,
    CASE
        WHEN delivered_dt <= promised_dt THEN 1
        ELSE 0
    END AS is_raw_on_time_flag,
    (freight_cost_usd + CASE WHEN expedite_flag = 1 THEN 275.0 ELSE 0.0 END) AS total_logistics_cost_usd,
    CASE
        WHEN qty_received >= qty_ordered AND quality_ok_flag THEN 1
        ELSE 0
    END AS is_fulfilled_clean_flag
FROM joined_lines;