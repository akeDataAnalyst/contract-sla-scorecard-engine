CREATE SCHEMA IF NOT EXISTS mart;

CREATE OR REPLACE TABLE mart.monthly_sla_scorecard AS
WITH base_agg AS (
    SELECT
        delivery_month,
        delivery_month_start,
        customer_id,
        supplier_id,
        supplier_region,
        lane,
        part_class,
        MAX(sla_target) AS sla_target,
        COUNT(*) AS total_lines,
        SUM(is_excluded_flag) AS excluded_lines,
        COUNT(*) - SUM(is_excluded_flag) AS measured_lines,
        SUM(is_raw_on_time_flag) AS raw_on_time_lines,
        SUM(is_adj_on_time_flag) AS adj_on_time_lines,
        SUM(is_adj_late_flag) AS adj_late_lines,
        SUM(expedite_flag) AS expedite_lines,
        SUM(is_fulfilled_clean_flag) AS fulfilled_clean_lines,
        SUM(freight_cost_usd) AS total_freight_usd,
        SUM(total_logistics_cost_usd) AS total_logistics_cost_usd,
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY planned_lead_time_days) AS p50_planned_lt_days,
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY actual_lead_time_days) AS p50_actual_lt_days,
        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY actual_lead_time_days) AS p90_actual_lt_days,
        AVG(lead_time_variance_days) AS avg_lt_variance_days
    FROM fct.adjusted_order_lines
    GROUP BY
        delivery_month,
        delivery_month_start,
        customer_id,
        supplier_id,
        supplier_region,
        lane,
        part_class
),
scored AS (
    SELECT
        *,
        ROUND(CAST(raw_on_time_lines AS DOUBLE) / NULLIF(total_lines, 0), 4) AS raw_attainment,
        ROUND(CAST(adj_on_time_lines AS DOUBLE) / NULLIF(measured_lines, 0), 4) AS adjusted_attainment,
        ROUND(CAST(excluded_lines AS DOUBLE) / NULLIF(total_lines, 0), 4) AS exclusion_rate,
        ROUND(CAST(expedite_lines AS DOUBLE) / NULLIF(total_lines, 0), 4) AS expedite_share,
        ROUND(total_logistics_cost_usd / NULLIF(fulfilled_clean_lines, 0), 2) AS cost_per_fulfilled_line_usd
    FROM base_agg
)
SELECT
    *,
    LAG(adjusted_attainment) OVER (
        PARTITION BY customer_id, supplier_id, lane, part_class
        ORDER BY delivery_month_start
    ) AS prev_month_adj_attainment,
    ROUND(
        adjusted_attainment - LAG(adjusted_attainment) OVER (
            PARTITION BY customer_id, supplier_id, lane, part_class
            ORDER BY delivery_month_start
        ),
        4
    ) AS mom_attainment_delta,
    ROUND(
        AVG(adjusted_attainment) OVER (
            PARTITION BY customer_id, supplier_id, lane, part_class
            ORDER BY delivery_month_start
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ),
        4
    ) AS rolling_3m_adj_attainment,
    RANK() OVER (
        PARTITION BY delivery_month, part_class
        ORDER BY adjusted_attainment DESC, total_lines DESC
    ) AS monthly_class_rank
FROM scored;

CREATE OR REPLACE TABLE mart.exclusion_reason_summary AS
SELECT
    delivery_month,
    customer_id,
    lane,
    part_class,
    effective_reason_code AS reason_code,
    COUNT(*) AS line_count,
    SUM(is_excluded_flag) AS excluded_line_count,
    SUM(excluded_event_days) AS total_excluded_days,
    ROUND(
        CAST(SUM(is_excluded_flag) AS DOUBLE)
        / NULLIF(SUM(SUM(is_excluded_flag)) OVER (PARTITION BY delivery_month), 0),
        4
    ) AS monthly_exclusion_share
FROM fct.adjusted_order_lines
GROUP BY
    delivery_month,
    customer_id,
    lane,
    part_class,
    effective_reason_code;

CREATE OR REPLACE TABLE mart.supplier_risk_mart AS
SELECT
    supplier_id,
    supplier_region,
    planted_late_supplier,
    COUNT(*) AS total_lines,
    SUM(is_adj_late_flag) AS adj_late_lines,
    ROUND(CAST(SUM(is_adj_late_flag) AS DOUBLE) / NULLIF(COUNT(*) - SUM(is_excluded_flag), 0), 4) AS adj_late_rate,
    ROUND(AVG(CASE WHEN single_source_flag THEN 1.0 ELSE 0.0 END), 4) AS single_source_share,
    PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY planned_lead_time_days) AS p50_planned_lt_days,
    PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY actual_lead_time_days) AS p50_actual_lt_days,
    PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY actual_lead_time_days) AS p90_actual_lt_days,
    ROUND(AVG(lead_time_variance_days), 2) AS mean_lt_variance_days,
    ROUND(SUM(total_logistics_cost_usd), 2) AS total_logistics_cost_usd,
    RANK() OVER (
        ORDER BY CAST(SUM(is_adj_late_flag) AS DOUBLE) / NULLIF(COUNT(*) - SUM(is_excluded_flag), 0) DESC
    ) AS late_risk_rank
FROM fct.adjusted_order_lines
GROUP BY
    supplier_id,
    supplier_region,
    planted_late_supplier;