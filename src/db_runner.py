from __future__ import annotations

from pathlib import Path
import duckdb
import pandas as pd

from config.settings import (
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    DUCKDB_PATH,
    SQL_DIR,
)

RAW_TABLES = [
    "order_lines",
    "shipments",
    "receipts",
    "parts_master",
    "suppliers",
    "contract_rules",
    "events",
]

REQUIRED_OBJECTS = [
    ("fct", "adjusted_order_lines"),
    ("mart", "monthly_sla_scorecard"),
    ("mart", "exclusion_reason_summary"),
    ("mart", "supplier_risk_mart"),
]


def _ensure_raw_parquet_exists(raw_dir: Path) -> None:
    missing = [t for t in RAW_TABLES if not (raw_dir / f"{t}.parquet").exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing raw Parquet files in {raw_dir}: {missing}. Run `python -m src.generator` first."
        )


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split a SQL script on semicolons while stripping full-line comments."""
    statements: list[str] = []
    for chunk in sql_text.split(";"):
        lines = [
            line for line in chunk.splitlines() if line.strip() and not line.strip().startswith("--")
        ]
        cleaned = "\n".join(lines).strip()
        if cleaned:
            statements.append(cleaned)
    return statements


def _verify_required_objects(con: duckdb.DuckDBPyConnection) -> None:
    existing = {
        (str(row[0]).lower(), str(row[1]).lower())
        for row in con.execute(
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            UNION
            SELECT table_schema, table_name
            FROM information_schema.views
            """
        ).fetchall()
    }
    missing = [
        f"{schema}.{name}"
        for schema, name in REQUIRED_OBJECTS
        if (schema.lower(), name.lower()) not in existing
    ]
    if missing:
        raise RuntimeError(
            f"DuckDB build finished but missing expected objects: {missing}. "
            "Check that sql/02_adjusted_order_facts.sql and sql/03_kpi_marts.sql are populated and saved."
        )


def build_duckdb_marts(
    raw_dir: Path = DATA_RAW_DIR,
    sql_dir: Path = SQL_DIR,
    db_path: Path = DUCKDB_PATH,
) -> duckdb.DuckDBPyConnection:
    """Register raw Parquet tables in DuckDB and execute staging, adjusted-facts, and KPI mart SQL."""
    _ensure_raw_parquet_exists(raw_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(db_path))

    for table in RAW_TABLES:
        parquet_file = str((raw_dir / f"{table}.parquet").resolve()).replace("'", "''")
        con.execute(
            f"CREATE OR REPLACE VIEW raw_{table} AS SELECT * FROM read_parquet('{parquet_file}');"
        )

    sql_files = [
        sql_dir / "01_staging_views.sql",
        sql_dir / "02_adjusted_order_facts.sql",
        sql_dir / "03_kpi_marts.sql",
    ]
    for sql_file in sql_files:
        if not sql_file.exists():
            raise FileNotFoundError(f"Required SQL file not found: {sql_file}")
        sql_text = sql_file.read_text(encoding="utf-8")
        for stmt in _split_sql_statements(sql_text):
            con.execute(stmt)

    _verify_required_objects(con)
    return con


def query_mart(
    sql: str,
    db_path: Path = DUCKDB_PATH,
    raw_dir: Path = DATA_RAW_DIR,
    sql_dir: Path = SQL_DIR,
) -> pd.DataFrame:
    """Execute a SQL query against the DuckDB scorecard database (building it if needed)."""
    if not db_path.exists():
        con = build_duckdb_marts(raw_dir=raw_dir, sql_dir=sql_dir, db_path=db_path)
    else:
        con = duckdb.connect(str(db_path))

    try:
        return con.execute(sql).df()
    finally:
        con.close()


def load_all_marts(
    db_path: Path = DUCKDB_PATH,
    raw_dir: Path = DATA_RAW_DIR,
    sql_dir: Path = SQL_DIR,
    rebuild: bool = False,
) -> dict[str, pd.DataFrame]:
    """Load key KPI marts and fact summaries as DataFrames."""
    if rebuild or not db_path.exists():
        con = build_duckdb_marts(raw_dir=raw_dir, sql_dir=sql_dir, db_path=db_path)
    else:
        con = duckdb.connect(str(db_path))
        _verify_required_objects(con)

    try:
        return {
            "monthly_sla_scorecard": con.execute(
                "SELECT * FROM mart.monthly_sla_scorecard ORDER BY delivery_month_start, customer_id, part_class, supplier_id;"
            ).df(),
            "exclusion_reason_summary": con.execute(
                "SELECT * FROM mart.exclusion_reason_summary ORDER BY delivery_month, excluded_line_count DESC;"
            ).df(),
            "supplier_risk_mart": con.execute(
                "SELECT * FROM mart.supplier_risk_mart ORDER BY late_risk_rank;"
            ).df(),
            "adjusted_order_lines": con.execute(
                "SELECT * FROM fct.adjusted_order_lines;"
            ).df(),
        }
    finally:
        con.close()