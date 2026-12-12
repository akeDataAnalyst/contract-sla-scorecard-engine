CREATE SCHEMA IF NOT EXISTS stg;

CREATE OR REPLACE VIEW stg.order_lines AS
SELECT
    CAST(order_line_id AS VARCHAR) AS order_line_id,
    CAST(po_id AS VARCHAR) AS po_id,
    UPPER(TRIM(CAST(customer_id AS VARCHAR))) AS customer_id,
    UPPER(TRIM(CAST(part_id AS VARCHAR))) AS part_id,
    UPPER(TRIM(CAST(supplier_id AS VARCHAR))) AS supplier_id,
    LOWER(TRIM(CAST(part_class AS VARCHAR))) AS part_class,
    CAST(qty_ordered AS INTEGER) AS qty_ordered,
    CAST(ordered_dt AS DATE) AS ordered_dt,
    CAST(promised_dt AS DATE) AS promised_dt,
    CAST(delivered_dt AS DATE) AS delivered_dt,
    STRFTIME(CAST(delivered_dt AS DATE), '%Y-%m') AS delivery_month,
    DATE_TRUNC('month', CAST(delivered_dt AS DATE))::DATE AS delivery_month_start,
    COALESCE(CAST(expedite_flag AS INTEGER), 0) AS expedite_flag
FROM raw_order_lines
WHERE order_line_id IS NOT NULL;

CREATE OR REPLACE VIEW stg.shipments AS
SELECT
    CAST(shipment_id AS VARCHAR) AS shipment_id,
    CAST(order_line_id AS VARCHAR) AS order_line_id,
    UPPER(TRIM(CAST(lane AS VARCHAR))) AS lane,
    UPPER(TRIM(CAST(carrier AS VARCHAR))) AS carrier,
    CAST(ship_dt AS DATE) AS ship_dt,
    CAST(arrival_dt AS DATE) AS arrival_dt,
    COALESCE(CAST(freight_cost_usd AS DOUBLE), 0.0) AS freight_cost_usd
FROM raw_shipments
WHERE order_line_id IS NOT NULL;

CREATE OR REPLACE VIEW stg.receipts AS
SELECT
    CAST(receipt_id AS VARCHAR) AS receipt_id,
    CAST(order_line_id AS VARCHAR) AS order_line_id,
    CAST(received_dt AS DATE) AS received_dt,
    COALESCE(CAST(qty_received AS INTEGER), 0) AS qty_received,
    COALESCE(CAST(quality_ok_flag AS BOOLEAN), TRUE) AS quality_ok_flag
FROM raw_receipts
WHERE order_line_id IS NOT NULL;

CREATE OR REPLACE VIEW stg.parts_master AS
SELECT
    UPPER(TRIM(CAST(part_id AS VARCHAR))) AS part_id,
    UPPER(TRIM(CAST(part_family AS VARCHAR))) AS part_family,
    LOWER(TRIM(CAST(part_class AS VARCHAR))) AS part_class,
    CAST(planned_lead_time_days AS INTEGER) AS planned_lead_time_days,
    COALESCE(CAST(repair_cost_usd AS DOUBLE), 0.0) AS repair_cost_usd,
    COALESCE(CAST(single_source_flag AS BOOLEAN), FALSE) AS single_source_flag
FROM raw_parts_master
WHERE part_id IS NOT NULL;

CREATE OR REPLACE VIEW stg.suppliers AS
SELECT
    UPPER(TRIM(CAST(supplier_id AS VARCHAR))) AS supplier_id,
    UPPER(TRIM(CAST(region AS VARCHAR))) AS region,
    COALESCE(CAST(planted_late_supplier AS BOOLEAN), FALSE) AS planted_late_supplier
FROM raw_suppliers
WHERE supplier_id IS NOT NULL;

CREATE OR REPLACE VIEW stg.contract_rules AS
SELECT
    UPPER(TRIM(CAST(customer_id AS VARCHAR))) AS customer_id,
    LOWER(TRIM(CAST(part_class AS VARCHAR))) AS part_class,
    CAST(sla_target AS DOUBLE) AS sla_target,
    COALESCE(CAST(grace_days AS INTEGER), 0) AS grace_days,
    COALESCE(CAST(exclusion_codes AS VARCHAR), '') AS exclusion_codes
FROM raw_contract_rules;

CREATE OR REPLACE VIEW stg.events AS
SELECT
    CAST(event_id AS VARCHAR) AS event_id,
    CAST(order_line_id AS VARCHAR) AS order_line_id,
    UPPER(TRIM(CAST(reason_code AS VARCHAR))) AS reason_code,
    COALESCE(CAST(event_days AS INTEGER), 0) AS event_days,
    CAST(recorded_dt AS DATE) AS recorded_dt
FROM raw_events
WHERE order_line_id IS NOT NULL;