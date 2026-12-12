from __future__ import annotations

from pathlib import Path
import duckdb
import pandas as pd
import pytest

from config.settings import CUSTOMERS, PART_CLASSES, SQL_DIR
from src.db_runner import build_duckdb_marts, load_all_marts
from src.export_scorecard import export_scorecard_outputs
from src.generator import generate_all_tables
from src.qa_checks import run_qa_checks


@pytest.fixture(scope="module")
def pipeline_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Generate a compact deterministic dataset, build DuckDB marts, and export Excel/HTML."""
    base_dir = tmp_path_factory.mktemp("scorecard_test_env")
    raw_dir = base_dir / "raw"
    processed_dir = base_dir / "processed"
    db_path = processed_dir / "test_scorecard.duckdb"
    excel_path = processed_dir / "test_scorecard.xlsx"
    html_path = processed_dir / "test_scorecard.html"

    generate_all_tables(output_dir=raw_dir, n_lines=2_400, seed=42)
    con = build_duckdb_marts(raw_dir=raw_dir, sql_dir=SQL_DIR, db_path=db_path)
    con.close()

    export_scorecard_outputs(
        db_path=db_path,
        excel_path=excel_path,
        html_path=html_path,
        rebuild_marts=False,
    )

    return {
        "raw_dir": raw_dir,
        "processed_dir": processed_dir,
        "db_path": db_path,
        "excel_path": excel_path,
        "html_path": html_path,
    }


def test_generator_and_qa_checks(pipeline_env: dict[str, Path]) -> None:
    """Verify generated tables, schemas, referential integrity, and planted patterns."""
    tables = {
        name: pd.read_parquet(pipeline_env["raw_dir"] / f"{name}.parquet")
        for name in [
            "order_lines",
            "shipments",
            "receipts",
            "parts_master",
            "suppliers",
            "contract_rules",
            "events",
        ]
    }
    assert len(tables["order_lines"]) == 2_400
    assert set(tables["order_lines"]["customer_id"]).issubset(set(CUSTOMERS))
    assert set(tables["order_lines"]["part_class"]).issubset(set(PART_CLASSES))

    qa = run_qa_checks(tables)
    assert qa["all_passed"] is True


def test_grace_days_rule_without_exclusions(pipeline_env: dict[str, Path]) -> None:
    """Verify deliveries arriving within grace_days after promised_dt are ON_TIME when unexcluded."""
    con = duckdb.connect(str(pipeline_env["db_path"]), read_only=True)
    try:
        df = con.execute(
            """
            SELECT
                order_line_id,
                part_class,
                grace_days,
                DATE_DIFF('day', promised_dt, delivered_dt) AS days_late_raw,
                raw_status,
                adjusted_status,
                is_excluded_flag,
                is_adj_on_time_flag,
                is_adj_late_flag
            FROM fct.adjusted_order_lines
            WHERE is_excluded_flag = 0
            """
        ).df()
    finally:
        con.close()

    assert not df.empty

    within_grace = df[df["days_late_raw"] <= df["grace_days"]]
    assert not within_grace.empty
    assert (within_grace["adjusted_status"] == "ON_TIME").all()
    assert (within_grace["is_adj_on_time_flag"] == 1).all()
    assert (within_grace["is_adj_late_flag"] == 0).all()

    beyond_grace = df[df["days_late_raw"] > df["grace_days"]]
    assert not beyond_grace.empty
    assert (beyond_grace["adjusted_status"] == "LATE").all()
    assert (beyond_grace["is_adj_late_flag"] == 1).all()
    assert (beyond_grace["is_adj_on_time_flag"] == 0).all()


def test_exclusion_codes_rule(pipeline_env: dict[str, Path]) -> None:
    """Verify lines with configured exclusion codes (CUSTOMER_CHANGE, FORCE_MAJEURE) are EXCLUDED."""
    con = duckdb.connect(str(pipeline_env["db_path"]), read_only=True)
    try:
        excluded_df = con.execute(
            """
            SELECT
                order_line_id,
                primary_excluded_code,
                exclusion_codes,
                adjusted_status,
                is_excluded_flag,
                is_adj_on_time_flag,
                is_adj_late_flag
            FROM fct.adjusted_order_lines
            WHERE primary_excluded_code IS NOT NULL
              AND STRPOS(exclusion_codes, primary_excluded_code) > 0
            """
        ).df()
    finally:
        con.close()

    assert not excluded_df.empty
    assert (excluded_df["adjusted_status"] == "EXCLUDED").all()
    assert (excluded_df["is_excluded_flag"] == 1).all()
    assert (excluded_df["is_adj_on_time_flag"] == 0).all()
    assert (excluded_df["is_adj_late_flag"] == 0).all()


def test_duckdb_marts_schema_and_values(pipeline_env: dict[str, Path]) -> None:
    """Verify all DuckDB KPI marts populate cleanly with valid attainment and cost metrics."""
    marts = load_all_marts(db_path=pipeline_env["db_path"], rebuild=False)
    scorecard = marts["monthly_sla_scorecard"]
    exclusions = marts["exclusion_reason_summary"]
    suppliers = marts["supplier_risk_mart"]

    assert not scorecard.empty
    assert not exclusions.empty
    assert not suppliers.empty

    assert "mom_attainment_delta" in scorecard.columns
    assert "rolling_3m_adj_attainment" in scorecard.columns
    assert "monthly_class_rank" in scorecard.columns

    valid_adj = scorecard["adjusted_attainment"].dropna()
    assert ((valid_adj >= 0.0) & (valid_adj <= 1.0)).all()
    assert (suppliers["late_risk_rank"] >= 1).all()


def test_excel_and_html_scorecard_exports(pipeline_env: dict[str, Path]) -> None:
    """Verify Excel workbook sheets and HTML executive narrative are created and non-empty."""
    excel_path = pipeline_env["excel_path"]
    html_path = pipeline_env["html_path"]

    assert excel_path.exists() and excel_path.stat().st_size > 0
    assert html_path.exists() and html_path.stat().st_size > 0

    xl = pd.ExcelFile(excel_path, engine="openpyxl")
    expected_sheets = {
        "customer_class_kpis",
        "monthly_scorecard_detail",
        "exclusion_reasons",
        "supplier_risk",
        "lane_leadtime_realism",
        "part_family_misses",
    }
    assert expected_sheets.issubset(set(xl.sheet_names))

    for sheet in expected_sheets:
        sheet_df = xl.parse(sheet)
        assert not sheet_df.empty

    html_text = html_path.read_text(encoding="utf-8")
    assert "Contract Service-Level Scorecard" in html_text
    assert "Adjusted SLA Attainment" in html_text