from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SQL_DIR = PROJECT_ROOT / "sql"
DUCKDB_PATH = DATA_PROCESSED_DIR / "scorecard_engine.duckdb"
EXCEL_SCORECARD_PATH = DATA_PROCESSED_DIR / "contract_sla_scorecard.xlsx"
HTML_NARRATIVE_PATH = DATA_PROCESSED_DIR / "executive_scorecard_narrative.html"

RANDOM_SEED = 42
START_DATE = "2024-01-01"
END_DATE = "2025-12-31"
SIMULATION_MONTHS = 24
TARGET_ORDER_LINES = 150_000

CUSTOMERS = ["CUST-AUH-01", "CUST-DXB-02", "CUST-DOH-03"]
PART_CLASSES = ["critical", "routine", "rotable"]
LANES = ["LANE-GCC-AIR", "LANE-EU-SEA", "LANE-ASIA-AIR", "LANE-CUSTOMS-HEAVY"]
CUSTOMS_HEAVY_LANE = "LANE-CUSTOMS-HEAVY"

NUM_SUPPLIERS = 15
NUM_PARTS = 360
LATE_SUPPLIERS = ["SUP-03", "SUP-07", "SUP-12"]
SHORT_LEADTIME_PART_FAMILIES = ["FAM-02", "FAM-05", "FAM-09"]

EVENT_REASON_CODES = ["CUSTOMER_CHANGE", "CUSTOMS_HOLD", "FORCE_MAJEURE"]
EXCLUDED_REASON_CODES = ["CUSTOMER_CHANGE", "FORCE_MAJEURE"]

SLA_TARGETS_BY_CLASS = {
    "critical": 0.96,
    "routine": 0.92,
    "rotable": 0.94,
}

GRACE_DAYS_BY_CLASS = {
    "critical": 1,
    "routine": 3,
    "rotable": 2,
}