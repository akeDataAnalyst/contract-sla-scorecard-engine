from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
import streamlit as st

from config.settings import (
    CUSTOMS_HEAVY_LANE,
    DATA_RAW_DIR,
    DUCKDB_PATH,
    END_DATE,
    LATE_SUPPLIERS,
    SHORT_LEADTIME_PART_FAMILIES,
    SQL_DIR,
    START_DATE,
)
from src.db_runner import build_duckdb_marts, load_all_marts

st.set_page_config(
    page_title="Contract Service-Level Scorecard Engine",
    page_icon="",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def _load_scorecard_data(db_path_str: str, raw_dir_str: str, sql_dir_str: str) -> dict[str, pd.DataFrame]:
    db_path = Path(db_path_str)
    raw_dir = Path(raw_dir_str)
    sql_dir = Path(sql_dir_str)
    if not db_path.exists():
        con = build_duckdb_marts(raw_dir=raw_dir, sql_dir=sql_dir, db_path=db_path)
        con.close()
    return load_all_marts(db_path=db_path, raw_dir=raw_dir, sql_dir=sql_dir, rebuild=False)


st.title("Contract Service-Level Scorecard Engine")
st.caption(
    f"24-Month MRO Contract SLA & Logistics Analytics ({START_DATE} to {END_DATE}) | "
    f"Planted Late Suppliers: {', '.join(LATE_SUPPLIERS)} | Customs-Heavy Lane: {CUSTOMS_HEAVY_LANE}"
)

with st.sidebar:
    st.header("Scorecard Filters")
    if st.button("Rebuild DuckDB Marts", use_container_width=True):
        st.cache_data.clear()
        con = build_duckdb_marts(raw_dir=DATA_RAW_DIR, sql_dir=SQL_DIR, db_path=DUCKDB_PATH)
        con.close()
        st.success("DuckDB marts rebuilt.")

try:
    marts = _load_scorecard_data(str(DUCKDB_PATH), str(DATA_RAW_DIR), str(SQL_DIR))
except Exception as exc:
    st.error(f"Could not load DuckDB scorecard marts: {exc}")
    st.stop()

scorecard_df = marts["monthly_sla_scorecard"].copy()
exclusions_df = marts["exclusion_reason_summary"].copy()
supplier_df = marts["supplier_risk_mart"].copy()
facts_df = marts["adjusted_order_lines"].copy()

with st.sidebar:
    all_months = sorted(scorecard_df["delivery_month"].dropna().unique().tolist())
    all_customers = sorted(scorecard_df["customer_id"].dropna().unique().tolist())
    all_classes = sorted(scorecard_df["part_class"].dropna().unique().tolist())
    all_lanes = sorted(scorecard_df["lane"].dropna().unique().tolist())

    selected_months = st.multiselect("Delivery Months", options=all_months, default=all_months)
    selected_customers = st.multiselect("Customers", options=all_customers, default=all_customers)
    selected_classes = st.multiselect("Part Classes", options=all_classes, default=all_classes)
    selected_lanes = st.multiselect("Shipping Lanes", options=all_lanes, default=all_lanes)

if not (selected_months and selected_customers and selected_classes and selected_lanes):
    st.warning("Select at least one month, customer, part class, and lane in the sidebar.")
    st.stop()

f_scorecard = scorecard_df[
    scorecard_df["delivery_month"].isin(selected_months)
    & scorecard_df["customer_id"].isin(selected_customers)
    & scorecard_df["part_class"].isin(selected_classes)
    & scorecard_df["lane"].isin(selected_lanes)
].copy()

f_exclusions = exclusions_df[
    exclusions_df["delivery_month"].isin(selected_months)
    & exclusions_df["customer_id"].isin(selected_customers)
    & exclusions_df["part_class"].isin(selected_classes)
    & exclusions_df["lane"].isin(selected_lanes)
].copy()

f_facts = facts_df[
    facts_df["delivery_month"].isin(selected_months)
    & facts_df["customer_id"].isin(selected_customers)
    & facts_df["part_class"].isin(selected_classes)
    & facts_df["lane"].isin(selected_lanes)
].copy()

# Top-level KPI strip
total_lines = int(f_scorecard["total_lines"].sum())
excluded_lines = int(f_scorecard["excluded_lines"].sum())
measured_lines = int(f_scorecard["measured_lines"].sum())
raw_ot_lines = int(f_scorecard["raw_on_time_lines"].sum())
adj_ot_lines = int(f_scorecard["adj_on_time_lines"].sum())
total_cost = float(f_scorecard["total_logistics_cost_usd"].sum())
clean_lines = int(f_scorecard["fulfilled_clean_lines"].sum())

raw_att_pct = (raw_ot_lines / total_lines * 100.0) if total_lines else 0.0
adj_att_pct = (adj_ot_lines / measured_lines * 100.0) if measured_lines else 0.0
excl_share_pct = (excluded_lines / total_lines * 100.0) if total_lines else 0.0
cost_per_line = (total_cost / clean_lines) if clean_lines else 0.0

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Adjusted SLA Attainment", f"{adj_att_pct:.2f}%")
k2.metric("Raw On-Time Attainment", f"{raw_att_pct:.2f}%")
k3.metric("Excluded Line Share", f"{excl_share_pct:.2f}%")
k4.metric("Measured Order Lines", f"{measured_lines:,d}")
k5.metric("Cost / Fulfilled Line", f"${cost_per_line:.2f}")

tab_sla, tab_excl, tab_sup, tab_cost = st.tabs(
    [
        "Monthly SLA Attainment",
        "Exclusions & Root Causes",
        "Supplier Risk & Lead Times",
        "Cost vs. Availability",
    ]
)

with tab_sla:
    st.subheader("Monthly Adjusted vs. Raw SLA Attainment")
    monthly_trend = (
        f_scorecard.groupby(["delivery_month", "delivery_month_start"], as_index=False)
        .agg(
            total_lines=("total_lines", "sum"),
            measured_lines=("measured_lines", "sum"),
            raw_on_time_lines=("raw_on_time_lines", "sum"),
            adj_on_time_lines=("adj_on_time_lines", "sum"),
        )
        .sort_values("delivery_month_start")
    )
    monthly_trend["Raw Attainment %"] = np.round(
        monthly_trend["raw_on_time_lines"] / monthly_trend["total_lines"].replace(0, np.nan) * 100.0, 2
    )
    monthly_trend["Adjusted Attainment %"] = np.round(
        monthly_trend["adj_on_time_lines"] / monthly_trend["measured_lines"].replace(0, np.nan) * 100.0, 2
    )
    monthly_trend["MoM Delta (pts)"] = monthly_trend["Adjusted Attainment %"].diff().round(2)
    monthly_trend["3M Rolling Avg %"] = monthly_trend["Adjusted Attainment %"].rolling(3, min_periods=1).mean().round(2)

    chart_df = monthly_trend.set_index("delivery_month")[["Adjusted Attainment %", "Raw Attainment %", "3M Rolling Avg %"]]
    st.line_chart(chart_df, height=280)

    st.markdown("### Attainment by Customer & Part Class")
    class_summary = (
        f_scorecard.groupby(["customer_id", "part_class"], as_index=False)
        .agg(
            sla_target=("sla_target", "max"),
            total_lines=("total_lines", "sum"),
            excluded_lines=("excluded_lines", "sum"),
            measured_lines=("measured_lines", "sum"),
            raw_on_time_lines=("raw_on_time_lines", "sum"),
            adj_on_time_lines=("adj_on_time_lines", "sum"),
        )
    )
    class_summary["SLA Target %"] = np.round(class_summary["sla_target"] * 100.0, 1)
    class_summary["Raw %"] = np.round(class_summary["raw_on_time_lines"] / class_summary["total_lines"].replace(0, np.nan) * 100.0, 2)
    class_summary["Adjusted %"] = np.round(class_summary["adj_on_time_lines"] / class_summary["measured_lines"].replace(0, np.nan) * 100.0, 2)
    class_summary["Gap vs Target (pts)"] = np.round(class_summary["Adjusted %"] - class_summary["SLA Target %"], 2)
    st.dataframe(
        class_summary[
            ["customer_id", "part_class", "SLA Target %", "Raw %", "Adjusted %", "Gap vs Target (pts)", "total_lines", "excluded_lines", "measured_lines"]
        ],
        use_container_width=True,
        hide_index=True,
    )

with tab_excl:
    st.subheader("Exclusions by Reason Code & Part Family Miss Concentration")
    col_l, col_r = st.columns([1, 1.3])

    with col_l:
        st.markdown("### Exclusion Share by Reason Code")
        reason_tbl = (
            f_exclusions.groupby("reason_code", as_index=False)
            .agg(
                total_lines=("line_count", "sum"),
                excluded_lines=("excluded_line_count", "sum"),
                excluded_days=("total_excluded_days", "sum"),
            )
            .sort_values("excluded_lines", ascending=False)
        )
        tot_excl = max(1, int(reason_tbl["excluded_lines"].sum()))
        reason_tbl["Share of Exclusions %"] = np.round(reason_tbl["excluded_lines"] / tot_excl * 100.0, 2)
        st.dataframe(reason_tbl, use_container_width=True, hide_index=True)

    with col_r:
        st.markdown("### Top Part Families by Contract-Adjusted Late Lines")
        fam_tbl = (
            f_facts.groupby(["part_family", "part_class"], as_index=False)
            .agg(
                total_lines=("order_line_id", "count"),
                adj_late_lines=("is_adj_late_flag", "sum"),
                p50_planned_lt=("planned_lead_time_days", lambda s: float(np.percentile(s, 50))),
                p90_actual_lt=("actual_lead_time_days", lambda s: float(np.percentile(s, 90))),
            )
            .sort_values("adj_late_lines", ascending=False)
        )
        tot_late = max(1, int(fam_tbl["adj_late_lines"].sum()))
        fam_tbl["Miss Share %"] = np.round(fam_tbl["adj_late_lines"] / tot_late * 100.0, 2)
        fam_tbl["Cum Miss %"] = np.round(fam_tbl["Miss Share %"].cumsum(), 2)
        fam_tbl["Planted Short LT"] = fam_tbl["part_family"].isin(SHORT_LEADTIME_PART_FAMILIES)
        st.dataframe(
            fam_tbl.head(12).round({"p50_planned_lt": 1, "p90_actual_lt": 1}),
            use_container_width=True,
            hide_index=True,
        )

with tab_sup:
    st.subheader("Supplier Risk Scoring & Lead-Time Realism (p50 vs. p90)")
    sup_scored = supplier_df.copy()
    sup_scored["p90_vs_p50_gap_days"] = np.round(
        sup_scored["p90_actual_lt_days"] - sup_scored["p50_planned_lt_days"], 1
    )
    sup_scored["risk_score"] = np.round(
        (sup_scored["adj_late_rate"].fillna(0.0) * 50.0)
        + (np.clip(sup_scored["mean_lt_variance_days"].fillna(0.0), 0.0, 20.0) / 20.0 * 25.0)
        + (sup_scored["single_source_share"].fillna(0.0) * 15.0)
        + (np.clip(sup_scored["p90_vs_p50_gap_days"].fillna(0.0), 0.0, 30.0) / 30.0 * 10.0),
        2,
    )
    sup_scored = sup_scored.sort_values("risk_score", ascending=False)
    st.dataframe(
        sup_scored[
            [
                "supplier_id",
                "supplier_region",
                "planted_late_supplier",
                "risk_score",
                "adj_late_rate",
                "single_source_share",
                "p50_planned_lt_days",
                "p50_actual_lt_days",
                "p90_actual_lt_days",
                "mean_lt_variance_days",
                "total_logistics_cost_usd",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

with tab_cost:
    st.subheader("Cost vs. Availability by Lane & Part Class")
    lane_cost = (
        f_scorecard.groupby(["lane", "part_class"], as_index=False)
        .agg(
            total_lines=("total_lines", "sum"),
            measured_lines=("measured_lines", "sum"),
            adj_on_time_lines=("adj_on_time_lines", "sum"),
            expedite_lines=("expedite_lines", "sum"),
            total_freight_usd=("total_freight_usd", "sum"),
            total_logistics_cost_usd=("total_logistics_cost_usd", "sum"),
            fulfilled_clean_lines=("fulfilled_clean_lines", "sum"),
            p90_actual_lt_days=("p90_actual_lt_days", "mean"),
        )
    )
    lane_cost["Adjusted Attainment %"] = np.round(
        lane_cost["adj_on_time_lines"] / lane_cost["measured_lines"].replace(0, np.nan) * 100.0, 2
    )
    lane_cost["Expedite Share %"] = np.round(
        lane_cost["expedite_lines"] / lane_cost["total_lines"].replace(0, np.nan) * 100.0, 2
    )
    lane_cost["Cost / Fulfilled Line ($)"] = np.round(
        lane_cost["total_logistics_cost_usd"] / lane_cost["fulfilled_clean_lines"].replace(0, np.nan), 2
    )
    lane_cost["Mean p90 Actual LT (d)"] = np.round(lane_cost["p90_actual_lt_days"], 1)

    st.dataframe(
        lane_cost[
            [
                "lane",
                "part_class",
                "Adjusted Attainment %",
                "Expedite Share %",
                "Mean p90 Actual LT (d)",
                "total_freight_usd",
                "total_logistics_cost_usd",
                "Cost / Fulfilled Line ($)",
            ]
        ].sort_values("Cost / Fulfilled Line ($)", ascending=False),
        use_container_width=True,
        hide_index=True,
    )