from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from config.settings import (
    CUSTOMERS,
    CUSTOMS_HEAVY_LANE,
    DATA_RAW_DIR,
    END_DATE,
    EVENT_REASON_CODES,
    GRACE_DAYS_BY_CLASS,
    LANES,
    LATE_SUPPLIERS,
    NUM_PARTS,
    NUM_SUPPLIERS,
    PART_CLASSES,
    RANDOM_SEED,
    SHORT_LEADTIME_PART_FAMILIES,
    SLA_TARGETS_BY_CLASS,
    START_DATE,
    TARGET_ORDER_LINES,
)


def _generate_suppliers(rng: np.random.Generator) -> pd.DataFrame:
    """LFA1-style supplier master including three planted late suppliers."""
    regions = ["UAE_GCC", "EUROPE", "NORTH_AMERICA", "ASIA_PACIFIC"]
    late_set = set(LATE_SUPPLIERS)
    rows = []
    for i in range(1, NUM_SUPPLIERS + 1):
        sid = f"SUP-{i:02d}"
        is_late = sid in late_set
        rows.append(
            {
                "supplier_id": sid,
                "supplier_name": f"AeroSupply Partner {i:02d}",
                "region": str(rng.choice(regions)),
                "planted_late_supplier": is_late,
                "base_delay_mean_days": float(rng.uniform(7.5, 13.5)) if is_late else float(rng.uniform(-1.5, 2.0)),
            }
        )
    return pd.DataFrame(rows)


def _generate_parts_master(rng: np.random.Generator, n_parts: int = NUM_PARTS) -> pd.DataFrame:
    """Parts master with planned lead times, repair cost, single-source flag, and planted short lead-time families."""
    families = [f"FAM-{i:02d}" for i in range(1, 16)]
    short_fams = set(SHORT_LEADTIME_PART_FAMILIES)
    rows = []
    for i in range(1, n_parts + 1):
        pid = f"PRT-{10000 + i}"
        fam = families[(i - 1) % len(families)]
        p_class = str(rng.choice(PART_CLASSES, p=[0.25, 0.45, 0.30]))
        is_short_lt = fam in short_fams

        if p_class == "rotable":
            planned_lt = int(rng.integers(12, 21)) if is_short_lt else int(rng.integers(25, 45))
            repair_cost = float(np.round(rng.uniform(4_500.0, 38_000.0), 2))
        elif p_class == "critical":
            planned_lt = int(rng.integers(5, 10)) if is_short_lt else int(rng.integers(10, 22))
            repair_cost = float(np.round(rng.uniform(1_200.0, 12_500.0), 2))
        else:
            planned_lt = int(rng.integers(6, 12)) if is_short_lt else int(rng.integers(12, 26))
            repair_cost = float(np.round(rng.uniform(180.0, 2_800.0), 2))

        true_lt_mult = float(rng.uniform(1.60, 2.15)) if is_short_lt else float(rng.uniform(0.88, 1.12))

        rows.append(
            {
                "part_id": pid,
                "part_family": fam,
                "part_class": p_class,
                "planned_lead_time_days": planned_lt,
                "planted_short_lt_family": is_short_lt,
                "actual_true_lt_multiplier": true_lt_mult,
                "repair_cost_usd": repair_cost,
                "single_source_flag": bool(rng.random() < (0.55 if p_class == "rotable" else 0.22)),
            }
        )
    return pd.DataFrame(rows)


def _generate_contract_rules() -> pd.DataFrame:
    """Contract rules by customer and part class: target SLA, grace days, and exclusion codes."""
    rows = []
    for cust in CUSTOMERS:
        for p_class in PART_CLASSES:
            rows.append(
                {
                    "customer_id": cust,
                    "part_class": p_class,
                    "sla_target": float(SLA_TARGETS_BY_CLASS[p_class]),
                    "grace_days": int(GRACE_DAYS_BY_CLASS[p_class]),
                    "exclusion_codes": "CUSTOMER_CHANGE|FORCE_MAJEURE",
                }
            )
    return pd.DataFrame(rows)


def generate_all_tables(
    output_dir: Path = DATA_RAW_DIR,
    n_lines: int = TARGET_ORDER_LINES,
    seed: int = RANDOM_SEED,
) -> dict[str, pd.DataFrame]:
    """Generate 24-month (~150k line) synthetic MRO contract scorecard tables and save as Parquet."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    suppliers_df = _generate_suppliers(rng)
    parts_df = _generate_parts_master(rng)
    rules_df = _generate_contract_rules()

    start_ts = pd.Timestamp(START_DATE)
    end_ts = pd.Timestamp(END_DATE)
    total_days = max(90, (end_ts - start_ts).days)

    part_ids = parts_df["part_id"].to_numpy()
    part_lookup = parts_df.set_index("part_id").to_dict("index")
    sup_ids = suppliers_df["supplier_id"].to_numpy()
    sup_lookup = suppliers_df.set_index("supplier_id").to_dict("index")
    late_set = set(LATE_SUPPLIERS)

    day_offsets = rng.integers(0, total_days - 50, size=n_lines)
    ordered_dates = start_ts + pd.to_timedelta(day_offsets, unit="D")

    chosen_customers = rng.choice(CUSTOMERS, size=n_lines, p=[0.45, 0.35, 0.20])
    chosen_parts = rng.choice(part_ids, size=n_lines)
    chosen_suppliers = rng.choice(sup_ids, size=n_lines)
    chosen_lanes = rng.choice(LANES, size=n_lines, p=[0.30, 0.24, 0.20, 0.26])
    carriers = ["CARRIER-A", "CARRIER-B", "CARRIER-C", "CARRIER-D"]
    chosen_carriers = rng.choice(carriers, size=n_lines)

    order_rows: list[dict[str, object]] = []
    ship_rows: list[dict[str, object]] = []
    receipt_rows: list[dict[str, object]] = []
    event_rows: list[dict[str, object]] = []

    for idx in range(n_lines):
        line_id = f"OL-{idx + 1:07d}"
        po_id = f"PO-{(idx // 3) + 1:06d}"
        cust_id = str(chosen_customers[idx])
        pid = str(chosen_parts[idx])
        sid = str(chosen_suppliers[idx])
        lane = str(chosen_lanes[idx])
        carrier = str(chosen_carriers[idx])

        p_meta = part_lookup[pid]
        s_meta = sup_lookup[sid]
        p_class = str(p_meta["part_class"])
        planned_lt = int(p_meta["planned_lead_time_days"])

        ord_dt = pd.Timestamp(ordered_dates[idx])
        promised_dt = ord_dt + pd.Timedelta(days=planned_lt)

        # Planted patterns:
        # 1) Three late suppliers (SUP-03, SUP-07, SUP-12) via positive delay mean
        # 2) Short planned lead times on FAM-02, FAM-05, FAM-09 via actual_true_lt_multiplier > 1.6
        # 3) Customs-heavy lane (LANE-CUSTOMS-HEAVY) with higher CUSTOMS_HOLD events & transit lag
        # 4) Customer-caused changes (CUSTOMER_CHANGE) and FORCE_MAJEURE events for exclusions
        base_actual_lt = planned_lt * float(p_meta["actual_true_lt_multiplier"]) + float(
            rng.normal(s_meta["base_delay_mean_days"], 2.4)
        )
        transit_days = int(np.clip(rng.integers(2, 6) + (9 if lane == CUSTOMS_HEAVY_LANE else 0), 1, 28))

        has_event = bool(rng.random() < (0.34 if lane == CUSTOMS_HEAVY_LANE else 0.12))
        event_days = 0
        if has_event:
            if lane == CUSTOMS_HEAVY_LANE and rng.random() < 0.70:
                reason_code = "CUSTOMS_HOLD"
            else:
                reason_code = str(rng.choice(EVENT_REASON_CODES, p=[0.48, 0.32, 0.20]))
            event_days = int(rng.integers(3, 15))
            event_rows.append(
                {
                    "event_id": f"EVT-{len(event_rows) + 1:07d}",
                    "order_line_id": line_id,
                    "reason_code": reason_code,
                    "event_days": event_days,
                    "recorded_dt": (ord_dt + pd.Timedelta(days=max(1, planned_lt // 2))).strftime("%Y-%m-%d"),
                }
            )

        actual_lt = max(1, int(round(base_actual_lt + event_days)))
        ship_dt = ord_dt + pd.Timedelta(days=max(1, actual_lt - transit_days))
        arr_dt = ship_dt + pd.Timedelta(days=transit_days)
        deliv_dt = min(end_ts, arr_dt + pd.Timedelta(days=int(rng.integers(0, 3))))

        qty_ord = int(rng.integers(1, 5)) if p_class == "rotable" else int(rng.integers(2, 25))
        expedite_flag = int(p_class == "critical" and actual_lt > planned_lt + 2 and rng.random() < 0.35)
        freight_cost = float(
            np.round(
                (145.0 if lane != "LANE-EU-SEA" else 70.0)
                + (275.0 if expedite_flag else 0.0)
                + qty_ord * float(rng.uniform(4.0, 18.0)),
                2,
            )
        )
        quality_ok = bool(rng.random() > (0.045 if sid in late_set else 0.015))

        order_rows.append(
            {
                "order_line_id": line_id,
                "po_id": po_id,
                "customer_id": cust_id,
                "part_id": pid,
                "supplier_id": sid,
                "part_class": p_class,
                "qty_ordered": qty_ord,
                "ordered_dt": ord_dt.strftime("%Y-%m-%d"),
                "promised_dt": promised_dt.strftime("%Y-%m-%d"),
                "delivered_dt": deliv_dt.strftime("%Y-%m-%d"),
                "expedite_flag": expedite_flag,
            }
        )
        ship_rows.append(
            {
                "shipment_id": f"SHP-{idx + 1:07d}",
                "order_line_id": line_id,
                "lane": lane,
                "carrier": carrier,
                "ship_dt": ship_dt.strftime("%Y-%m-%d"),
                "arrival_dt": arr_dt.strftime("%Y-%m-%d"),
                "freight_cost_usd": freight_cost,
            }
        )
        receipt_rows.append(
            {
                "receipt_id": f"RCP-{idx + 1:07d}",
                "order_line_id": line_id,
                "received_dt": deliv_dt.strftime("%Y-%m-%d"),
                "qty_received": qty_ord if quality_ok else max(0, qty_ord - 1),
                "quality_ok_flag": quality_ok,
            }
        )

    tables = {
        "order_lines": pd.DataFrame(order_rows),
        "shipments": pd.DataFrame(ship_rows),
        "receipts": pd.DataFrame(receipt_rows),
        "parts_master": parts_df,
        "suppliers": suppliers_df,
        "contract_rules": rules_df,
        "events": pd.DataFrame(event_rows),
    }

    for name, df in tables.items():
        df.to_parquet(output_dir / f"{name}.parquet", index=False)

    return tables


if __name__ == "__main__":
    generated = generate_all_tables()
    for name, df in generated.items():
        print(f"{name}.parquet -> {len(df):,d} rows")