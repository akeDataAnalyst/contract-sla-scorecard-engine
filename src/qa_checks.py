from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from config.settings import (
    CUSTOMERS,
    CUSTOMS_HEAVY_LANE,
    DATA_RAW_DIR,
    LATE_SUPPLIERS,
    PART_CLASSES,
    SHORT_LEADTIME_PART_FAMILIES,
)


def load_raw_tables(raw_dir: Path = DATA_RAW_DIR) -> dict[str, pd.DataFrame]:
    """Load all 7 raw Parquet tables from data/raw/."""
    names = [
        "order_lines",
        "shipments",
        "receipts",
        "parts_master",
        "suppliers",
        "contract_rules",
        "events",
    ]
    return {name: pd.read_parquet(raw_dir / f"{name}.parquet") for name in names}


def run_qa_checks(tables: dict[str, pd.DataFrame]) -> dict[str, object]:
    """Run structural integrity, chronological, and planted-pattern verification checks."""
    orders = tables["order_lines"].copy()
    ships = tables["shipments"].copy()
    receipts = tables["receipts"].copy()
    parts = tables["parts_master"].copy()
    suppliers = tables["suppliers"].copy()
    rules = tables["contract_rules"].copy()
    events = tables["events"].copy()

    # 1. Row & schema checks
    expected_cols = {
        "order_lines": {"order_line_id", "po_id", "customer_id", "part_id", "supplier_id", "part_class", "qty_ordered", "ordered_dt", "promised_dt", "delivered_dt", "expedite_flag"},
        "shipments": {"shipment_id", "order_line_id", "lane", "carrier", "ship_dt", "arrival_dt", "freight_cost_usd"},
        "receipts": {"receipt_id", "order_line_id", "received_dt", "qty_received", "quality_ok_flag"},
        "parts_master": {"part_id", "part_family", "part_class", "planned_lead_time_days", "repair_cost_usd", "single_source_flag"},
        "suppliers": {"supplier_id", "region"},
        "contract_rules": {"customer_id", "part_class", "sla_target", "grace_days", "exclusion_codes"},
        "events": {"event_id", "order_line_id", "reason_code", "event_days", "recorded_dt"},
    }
    schema_ok = all(expected_cols[k].issubset(set(tables[k].columns)) for k in expected_cols)

    # 2. Referential integrity & uniqueness
    unique_lines = orders["order_line_id"].is_unique
    orphan_parts = int((~orders["part_id"].isin(parts["part_id"])).sum())
    orphan_suppliers = int((~orders["supplier_id"].isin(suppliers["supplier_id"])).sum())
    orphan_ship_lines = int((~ships["order_line_id"].isin(orders["order_line_id"])).sum())
    orphan_rcp_lines = int((~receipts["order_line_id"].isin(orders["order_line_id"])).sum())
    orphan_evt_lines = int((~events["order_line_id"].isin(orders["order_line_id"])).sum()) if not events.empty else 0

    # 3. Date chronology check
    ord_ts = pd.to_datetime(orders["ordered_dt"])
    deliv_ts = pd.to_datetime(orders["delivered_dt"])
    invalid_chronology = int((deliv_ts < ord_ts).sum())

    # 4. Verify planted patterns
    joined = (
        orders.merge(parts[["part_id", "part_family", "planned_lead_time_days"]], on="part_id", how="left")
        .merge(ships[["order_line_id", "lane", "freight_cost_usd"]], on="order_line_id", how="left")
    )
    joined["actual_lt_days"] = (pd.to_datetime(joined["delivered_dt"]) - pd.to_datetime(joined["ordered_dt"])).dt.days
    joined["lt_variance_days"] = joined["actual_lt_days"] - joined["planned_lead_time_days"]

    # Pattern A: 3 late suppliers have higher mean variance than remaining suppliers
    sup_var = joined.groupby("supplier_id")["lt_variance_days"].mean()
    late_mean_var = float(sup_var.loc[sup_var.index.isin(LATE_SUPPLIERS)].mean())
    other_mean_var = float(sup_var.loc[~sup_var.index.isin(LATE_SUPPLIERS)].mean())
    late_suppliers_verified = bool(late_mean_var > other_mean_var + 4.0)

    # Pattern B: Customs-heavy lane has highest customs hold share
    evt_lane = events.merge(ships[["order_line_id", "lane"]], on="order_line_id", how="left")
    customs_by_lane = (
        evt_lane[evt_lane["reason_code"] == "CUSTOMS_HOLD"]
        .groupby("lane")["event_id"]
        .count()
        .to_dict()
    )
    top_customs_lane = max(customs_by_lane, key=customs_by_lane.get) if customs_by_lane else ""
    customs_lane_verified = bool(top_customs_lane == CUSTOMS_HEAVY_LANE)

    # Pattern C: Customer-caused changes exist in events
    customer_change_count = int((events["reason_code"] == "CUSTOMER_CHANGE").sum()) if not events.empty else 0
    customer_change_verified = bool(customer_change_count > 0)

    # Pattern D: Planned lead times too short on SHORT_LEADTIME_PART_FAMILIES
    fam_var = joined.groupby("part_family")["lt_variance_days"].mean()
    short_fam_var = float(fam_var.loc[fam_var.index.isin(SHORT_LEADTIME_PART_FAMILIES)].mean())
    other_fam_var = float(fam_var.loc[~fam_var.index.isin(SHORT_LEADTIME_PART_FAMILIES)].mean())
    short_lt_verified = bool(short_fam_var > other_fam_var + 3.0)

    summary_df = pd.DataFrame(
        [
            {"check_name": "Schema & required columns", "status": "PASS" if schema_ok else "FAIL", "detail": f"{len(expected_cols)} tables checked"},
            {"check_name": "Unique order_line_id & FK integrity", "status": "PASS" if (unique_lines and orphan_parts + orphan_suppliers + orphan_ship_lines + orphan_rcp_lines + orphan_evt_lines == 0) else "FAIL", "detail": f"orders={len(orders):,d}"},
            {"check_name": "Date chronology (delivered >= ordered)", "status": "PASS" if invalid_chronology == 0 else "FAIL", "detail": f"invalid_rows={invalid_chronology}"},
            {"check_name": "Planted: 3 late suppliers", "status": "PASS" if late_suppliers_verified else "WARN", "detail": f"late_avg_var={late_mean_var:.1f}d vs others={other_mean_var:.1f}d"},
            {"check_name": "Planted: customs-heavy lane", "status": "PASS" if customs_lane_verified else "WARN", "detail": f"top_customs_lane={top_customs_lane}"},
            {"check_name": "Planted: customer-change exclusions", "status": "PASS" if customer_change_verified else "WARN", "detail": f"customer_change_events={customer_change_count:,d}"},
            {"check_name": "Planted: short planned lead times", "status": "PASS" if short_lt_verified else "WARN", "detail": f"short_fam_var={short_fam_var:.1f}d vs others={other_fam_var:.1f}d"},
        ]
    )

    return {
        "row_counts": {k: int(len(v)) for k, v in tables.items()},
        "customers_count": int(orders["customer_id"].nunique()),
        "part_classes": sorted(rules["part_class"].unique().tolist()),
        "summary_df": summary_df,
        "all_passed": bool((summary_df["status"] == "PASS").all()),
    }


if __name__ == "__main__":
    raw = load_raw_tables()
    res = run_qa_checks(raw)
    print(res["summary_df"].to_string(index=False))