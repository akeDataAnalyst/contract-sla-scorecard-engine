# **Contract Service-Level Scorecard Engine**
[![Live Demo](https://img.shields.io/badge/Streamlit-Live%20Demo-brightgreen)](https://contract-sla-scorecard-engine-m74gtjxnyso2iykribokoz.streamlit.app/)

---

An automated, SQL-first service-level reporting and supply chain governance engine built with Python, DuckDB, and Streamlit. Designed for aerospace MRO and aftermarket parts distribution, it reconciles 24 months of raw order, shipment, receipt, and disruption event records (`150,000` order lines) against customer-specific contractual SLA terms - applying part-class grace days and exclusion rules-to produce auditable monthly scorecards, supplier risk rankings, pivot-ready Excel workbooks, and one-page executive narratives.

---

## **Problem**

In aerospace maintenance, repair, and overhaul (MRO) supply chains, measuring on-time delivery directly from raw ERP timestamps (`delivered_dt <= promised_dt`) distorts operational reality and undermines customer and supplier governance:

* **Contractual Blind Spots:** Raw delivery comparisons penalize suppliers and logistics teams for customer-initiated schedule changes (`CUSTOMER_CHANGE`) and force majeure events (`FORCE_MAJEURE`), while overlooking contract-negotiated grace windows by part criticality (`critical`, `routine`, `rotable`).
* **Unattributed Delay Root Causes:** Without structured event reconciliation, customer-excludable delays are conflated with carrier customs holds (`CUSTOMS_HOLD`), chronic supplier lateness, and unrealistic master lead-time settings.
* **Ineffective Expedite Spend:** Teams reactively pay premium expedite fees on late orders without visibility into whether spend improves SLA attainment or merely inflates unit fulfillment cost.
* **Manual Reporting Friction:** Compiling monthly customer business reviews (CBRs) and supplier scorecards manually in spreadsheets introduces formula drift, inconsistent window logic, and slow root-cause drill-downs.

---

## **Solution**

The Contract Service-Level Scorecard Engine implements a deterministic, end-to-end analytics pipeline that enforces contractual rules in SQL and publishes decision-ready outputs across three layers:

1. **Contract-Adjusted SQL Reconciliation (`sql/` & `src/db_runner.py`):**
   * Standardizes 7 relational tables (`order_lines`, `shipments`, `receipts`, `parts_master`, `suppliers`, `contract_rules`, `events`) into `stg` views.
   * Evaluates every order line in `fct.adjusted_order_lines` against customer/part-class `grace_days` and contractual `exclusion_codes`, classifying each line as `ON_TIME`, `LATE`, or `EXCLUDED`.
   * Materializes `mart.monthly_sla_scorecard`, `mart.exclusion_reason_summary`, and `mart.supplier_risk_mart` using SQL window functions (`LAG`, 3-month rolling averages, and `RANK`).
2. **Root-Cause, Risk & Cost-Trade-Off Analytics (`notebooks/`):**
   * Quantifies contract-reconciliation lift (+17 to +20 percentage points over raw attainment), isolates `11,837` excluded lines (`71.2%` `CUSTOMER_CHANGE`, `28.8%` `FORCE_MAJEURE`), and keeps `14,684` `CUSTOMS_HOLD` lines visible in measured performance.
   * Ranks suppliers on a composite risk score combining adjusted late rate, mean lead-time variance, single-source exposure, and `p90`–`p50` lead-time spread—isolating chronic late suppliers (`SUP-07` at `99.65%` late rate, `SUP-12` at `98.33%`, and `SUP-03` at `98.23%`).
   * Audits master lead-time realism (`p50` and `p90` planned vs. actual) across part families (`FAM-02`, `FAM-05`, `FAM-09`) and evaluates logistics cost per fulfilled line across shipping lanes (`LANE-CUSTOMS-HEAVY` at `$426.97`/line and `15.67%` attainment on critical parts) and expedite flags (`$840.67`/line with `0.00%` attainment on expedited critical lines).
3. **Automated Deliverables, Dashboard & Rule Verification (`src/export_scorecard.py`, `app/scorecard_app.py`, `tests/`):**
   * Exports multi-tab, pivot-ready Excel workbooks and HTML executive summaries directly from DuckDB marts.
   * Provides an interactive Streamlit dashboard for filtering monthly attainment, exclusions, supplier risk, and lane cost trade-offs.
   * Enforces contractual grace-day, exclusion, mart-schema, and export integrity via automated `pytest` unit tests.

---

## **Tech Stack**

| Layer | Technologies | Purpose |
| :--- | :--- | :--- |
| **Analytical Database & SQL** | DuckDB, SQL (CTEs, Window Functions, `PERCENTILE_CONT`) | Staging views, contract-adjusted order facts, and KPI mart materialization |
| **Data Engineering & QA** | Python 3.11+, Pandas, NumPy, PyArrow (Parquet) | Synthetic 24-month MRO dataset generation (`150,000` lines) and schema/referential QA |
| **Reporting & Visualization** | OpenPyXL, HTML/CSS, Streamlit | Pivot-ready Excel scorecards, one-page executive narratives, and interactive exploration |
| **Testing & Workflows** | Pytest, Jupyter Notebooks, Git | Automated contract-rule verification and reproducible analytical notebooks |

### **Repository Structure**

```text
contract-sla-scorecard-engine/
├── app/
│   └── scorecard_app.py                     # Interactive Streamlit scorecard & trade-off explorer
├── config/
│   └── settings.py                          # Contract targets, grace days, exclusions, and simulation parameters
├── data/
│   ├── raw/                                 # Generated Parquet tables (7 relational entities)
│   └── processed/                           # DuckDB database, Excel scorecard, and HTML executive summary
├── notebooks/
│   ├── 01_data_generation_and_qa.ipynb      # Synthetic dataset generation and referential/planted QA checks
│   ├── 02_sql_scorecard_and_root_cause.ipynb  # Adjusted vs. raw attainment, exclusions, Pareto misses, MoM trends
│   └── 03_supplier_risk_and_cost_tradeoff.ipynb # Supplier risk scoring, p50/p90 lead times, lane & expedite costs
├── sql/
│   ├── 01_staging_views.sql                 # Standardized staging layer over raw Parquet files
│   ├── 02_adjusted_order_facts.sql          # Line-level grace-day, exclusion, and logistics cost logic
│   └── 03_kpi_marts.sql                     # Monthly scorecard, exclusion summary, and supplier risk marts
├── src/
│   ├── generator.py                         # Deterministic 24-month MRO data generator with planted patterns
│   ├── qa_checks.py                         # Automated data quality and anomaly verification suite
│   ├── db_runner.py                         # Statement-by-statement DuckDB builder and mart query interface
│   └── export_scorecard.py                  # Excel workbook and HTML executive narrative generator
├── tests/
│   └── test_scorecard_rules.py              # Pytest suite validating grace days, exclusions, marts, and exports
├── requirements.txt
└── README.md

 ```
 ---
       
 ## **Developed by Aklilu Abera | Supply chain Data Analyst** 
