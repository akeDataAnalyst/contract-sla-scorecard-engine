from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from config.settings import (
    CUSTOMS_HEAVY_LANE,
    DATA_PROCESSED_DIR,
    DUCKDB_PATH,
    END_DATE,
    EXCEL_SCORECARD_PATH,
    HTML_NARRATIVE_PATH,
    LATE_SUPPLIERS,
    SHORT_LEADTIME_PART_FAMILIES,
    START_DATE,
)
from src.db_runner import load_all_marts


def _build_pivot_ready_tables(marts: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Prepare clean, flat, pivot-table-ready tables for Excel and HTML reporting."""
    scorecard = marts["monthly_sla_scorecard"].copy()
    exclusions = marts["exclusion_reason_summary"].copy()
    suppliers = marts["supplier_risk_mart"].copy()
    facts = marts["adjusted_order_lines"].copy()

    # 1. Pivot-ready monthly customer & part-class table
    cust_class_pivot_ready = (
        scorecard.groupby(["delivery_month", "customer_id", "part_class"], as_index=False)
        .agg(
            sla_target=("sla_target", "max"),
            total_lines=("total_lines", "sum"),
            excluded_lines=("excluded_lines", "sum"),
            measured_lines=("measured_lines", "sum"),
            raw_on_time_lines=("raw_on_time_lines", "sum"),
            adj_on_time_lines=("adj_on_time_lines", "sum"),
            adj_late_lines=("adj_late_lines", "sum"),
            total_logistics_cost_usd=("total_logistics_cost_usd", "sum"),
            fulfilled_clean_lines=("fulfilled_clean_lines", "sum"),
        )
    )
    cust_class_pivot_ready["raw_attainment_pct"] = np.round(
        (cust_class_pivot_ready["raw_on_time_lines"] / cust_class_pivot_ready["total_lines"].replace(0, np.nan)) * 100.0,
        2,
    )
    cust_class_pivot_ready["adjusted_attainment_pct"] = np.round(
        (cust_class_pivot_ready["adj_on_time_lines"] / cust_class_pivot_ready["measured_lines"].replace(0, np.nan)) * 100.0,
        2,
    )
    cust_class_pivot_ready["attainment_gap_vs_target_pct"] = np.round(
        cust_class_pivot_ready["adjusted_attainment_pct"] - (cust_class_pivot_ready["sla_target"] * 100.0),
        2,
    )
    cust_class_pivot_ready["cost_per_fulfilled_line_usd"] = np.round(
        cust_class_pivot_ready["total_logistics_cost_usd"]
        / cust_class_pivot_ready["fulfilled_clean_lines"].replace(0, np.nan),
        2,
    )

    # 2. Lane & lead-time realism table (p50 vs p90)
    lane_summary = (
        facts.groupby(["delivery_month", "lane", "part_class"], as_index=False)
        .agg(
            order_lines=("order_line_id", "count"),
            excluded_lines=("is_excluded_flag", "sum"),
            adj_late_lines=("is_adj_late_flag", "sum"),
            p50_planned_lt=("planned_lead_time_days", lambda s: float(np.percentile(s, 50))),
            p50_actual_lt=("actual_lead_time_days", lambda s: float(np.percentile(s, 50))),
            p90_actual_lt=("actual_lead_time_days", lambda s: float(np.percentile(s, 90))),
            total_freight_usd=("freight_cost_usd", "sum"),
        )
        .round({"p50_planned_lt": 1, "p50_actual_lt": 1, "p90_actual_lt": 1, "total_freight_usd": 2})
    )

    # 3. Part family miss concentration
    fam_misses = (
        facts.groupby(["part_family", "part_class"], as_index=False)
        .agg(
            total_lines=("order_line_id", "count"),
            adj_late_lines=("is_adj_late_flag", "sum"),
            p50_planned_lt=("planned_lead_time_days", lambda s: float(np.percentile(s, 50))),
            p90_actual_lt=("actual_lead_time_days", lambda s: float(np.percentile(s, 90))),
            total_logistics_cost_usd=("total_logistics_cost_usd", "sum"),
        )
        .sort_values("adj_late_lines", ascending=False)
    )
    total_late = max(1, int(fam_misses["adj_late_lines"].sum()))
    fam_misses["miss_share_pct"] = np.round((fam_misses["adj_late_lines"] / total_late) * 100.0, 2)
    fam_misses["cum_miss_share_pct"] = np.round(fam_misses["miss_share_pct"].cumsum(), 2)

    return {
        "customer_class_kpis": cust_class_pivot_ready,
        "monthly_scorecard_detail": scorecard,
        "exclusion_reasons": exclusions,
        "supplier_risk": suppliers,
        "lane_leadtime_realism": lane_summary,
        "part_family_misses": fam_misses,
    }


def _render_html_narrative(
    marts: dict[str, pd.DataFrame],
    pivot_tables: dict[str, pd.DataFrame],
) -> str:
    """Render a clean one-page executive HTML narrative summarizing KPIs, findings, and actions."""
    facts = marts["adjusted_order_lines"]
    fam_misses = pivot_tables["part_family_misses"]
    sup_df = marts["supplier_risk_mart"]

    total_lines = int(len(facts))
    measured_lines = int((facts["is_excluded_flag"] == 0).sum())
    raw_rate = float(facts["is_raw_on_time_flag"].mean()) * 100.0 if total_lines else 0.0
    adj_rate = (
        float(facts.loc[facts["is_excluded_flag"] == 0, "is_adj_on_time_flag"].mean()) * 100.0
        if measured_lines
        else 0.0
    )
    excl_rate = float(facts["is_excluded_flag"].mean()) * 100.0 if total_lines else 0.0
    top8_share = float(fam_misses.head(8)["miss_share_pct"].sum()) if not fam_misses.empty else 0.0
    top_late_sups = ", ".join(sup_df.sort_values("late_risk_rank").head(3)["supplier_id"].tolist()) if not sup_df.empty else ", ".join(LATE_SUPPLIERS)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Contract Service-Level Scorecard — Executive Narrative</title>
  <style>
    body {{ font-family: Arial, Helvetica, sans-serif; margin: 32px; color: #1f2937; line-height: 1.5; }}
    h1 {{ color: #0f172a; margin-bottom: 4px; }}
    .meta {{ color: #4b5563; font-size: 0.92em; margin-bottom: 20px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 22px; }}
    .kpi-card {{ border: 1px solid #d1d5db; border-radius: 6px; padding: 12px; background: #f9fafb; }}
    .kpi-label {{ font-size: 0.8em; color: #4b5563; text-transform: uppercase; }}
    .kpi-val {{ font-size: 1.35em; font-weight: bold; color: #111827; margin-top: 4px; }}
    h2 {{ border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; margin-top: 22px; color: #111827; }}
    ul {{ margin-top: 6px; }}
    li {{ margin-bottom: 6px; }}
    .note {{ background: #fffbeb; border-left: 4px solid #d97706; padding: 10px 14px; margin-top: 20px; font-size: 0.9em; }}
  </style>
</head>
<body>
  <h1>Contract Service-Level Scorecard — Executive Narrative</h1>
  <div class="meta">Coverage: {START_DATE} to {END_DATE} (24 Months) | Order Lines Evaluated: {total_lines:,d} | Customers: 3</div>

  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">Adjusted SLA Attainment</div>
      <div class="kpi-val">{adj_rate:.2f}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Raw On-Time Attainment</div>
      <div class="kpi-val">{raw_rate:.2f}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Excluded Line Share</div>
      <div class="kpi-val">{excl_rate:.2f}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Top 8 Families Miss Share</div>
      <div class="kpi-val">{top8_share:.1f}%</div>
    </div>
  </div>

  <h2>Headline Findings</h2>
  <ul>
    <li><strong>Adjusted vs. Raw Attainment:</strong> Adjusted attainment stands at <strong>{adj_rate:.2f}%</strong> vs. <strong>{raw_rate:.2f}%</strong> raw after applying contract grace days and excluding valid <code>CUSTOMER_CHANGE</code> and <code>FORCE_MAJEURE</code> events ({excl_rate:.2f}% of order lines).</li>
    <li><strong>Miss Concentration &amp; Short Lead Times:</strong> The top 8 part families account for <strong>{top8_share:.1f}%</strong> of contract-adjusted late lines, driven heavily by understated master planned lead times on families such as <code>{", ".join(SHORT_LEADTIME_PART_FAMILIES)}</code>.</li>
    <li><strong>Supplier &amp; Customs Lane Pressure:</strong> Highest-risk suppliers (<code>{top_late_sups}</code>) and <code>{CUSTOMS_HEAVY_LANE}</code> drive disproportionate lead-time variance and logistics cost per fulfilled line.</li>
  </ul>

  <h2>Priority Recommendations</h2>
  <ul>
    <li><strong>Supplier Recovery Plans:</strong> Escalate the three weakest suppliers with corrective lead-time and quality commitments (Owner: Supplier Management).</li>
    <li><strong>Master Lead-Time Recalibration:</strong> Update planned lead times in master data where actual <code>p90</code> exceeds plan (Owner: Planning, Supply Chain Specialist).</li>
    <li><strong>Customs Lane Pre-Clearance:</strong> Streamline customs documentation and lane routing on <code>{CUSTOMS_HEAVY_LANE}</code> (Owner: Logistics).</li>
    <li><strong>Expedite &amp; Governance Discipline:</strong> Restrict expedites to critical parts, defend exclusions with event evidence in monthly/quarterly reviews, and version SQL marts in source control (Owner: Supply Chain Specialist, PMO).</li>
  </ul>

  <div class="note">
    <strong>Data Note:</strong> Metrics reflect planted operational patterns in a synthetic 24-month dataset generated for portfolio demonstration; production AMOS and SAP ERP table structures and contract governance rules vary by operator.
  </div>
</body>
</html>
"""
    return html


def export_scorecard_outputs(
    db_path: Path = DUCKDB_PATH,
    excel_path: Path = EXCEL_SCORECARD_PATH,
    html_path: Path = HTML_NARRATIVE_PATH,
    rebuild_marts: bool = True,
) -> dict[str, Path]:
    """Export pivot-ready Excel workbook and one-page HTML narrative from DuckDB marts."""
    excel_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.parent.mkdir(parents=True, exist_ok=True)

    marts = load_all_marts(db_path=db_path, rebuild=rebuild_marts)
    pivot_tables = _build_pivot_ready_tables(marts)

    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        for sheet_name, df in pivot_tables.items():
            safe_name = sheet_name[:31]
            df.to_excel(writer, sheet_name=safe_name, index=False)

    html_content = _render_html_narrative(marts, pivot_tables)
    html_path.write_text(html_content, encoding="utf-8")

    return {
        "excel_scorecard": excel_path,
        "html_narrative": html_path,
    }


if __name__ == "__main__":
    paths = export_scorecard_outputs()
    for k, p in paths.items():
        print(f"Exported {k}: {p}")