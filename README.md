# Saffron Valley Foods — Finance Operations & Reconciliation Dashboard

A strictly **READ-ONLY / decision-support** Streamlit finance operations dashboard and deterministic `Decimal` reconciliation engine for **Saffron Valley Foods Pvt Ltd** (November 2026 close as of `2026-11-30`, Friday vendor payment run staged for `2026-12-04`).

> **Security & Operational Guardrail:** This system never initiates bank transfers, executes live payouts, or writes to any external ERP/accounting ledger.

---

## Project Structure

- [app.py](app.py) — Production Streamlit control tower with 5 interactive views, sidebar live file uploaders (CSVs & PDFs), CFO 16:45 email delta toggle, and CSV downloads.
- [reconciliation_engine.py](reconciliation_engine.py) — Deterministic `Decimal`-precision engine handling ingestion, PDF parsing, deduplication, AR reconciliation, AR ageing, Stop-Supply flagging, and Friday payment run staging.
- [test_reconciliation.py](test_reconciliation.py) — Automated `pytest` verification suite covering all mandatory totals, anomalies, and edge cases.
- `DATA/` — Source November 2026 CSVs and PDFs (resolved case-insensitively across `DATA/` or `data/`).
- Generated Audit Outputs:
  - [matches.csv](matches.csv) — Bank receipt & internal sweep reconciliation across Northstar Bank and Coastal Bank.
  - [ageing.csv](ageing.csv) — Customer & invoice-level AR ageing as of `2026-11-30` with Stop-Supply flags.
  - [friday_payment_run.csv](friday_payment_run.csv) — Staged `2026-12-04` vendor payment run with MSME priorities and BEC quarantine controls.
- Documentation: [DECISIONS.md](DECISIONS.md), [AI_USE.md](AI_USE.md), [requirements.txt](requirements.txt).

---

## Quick Start

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Run standalone reconciliation & regenerate CSVs:**
   ```bash
   python reconciliation_engine.py
   ```
3. **Run automated tests:**
   ```bash
   python -m pytest -v
   ```
4. **Launch the Streamlit dashboard:**
   ```bash
   streamlit run app.py
   ```

---

## Verified November 2026 Close Summary

| Metric | Verified Amount |
|---|---:|
| Nagpur Branch Unposted Invoices (4 PDFs) | ₹1,55,580.00 |
| Total Approved Credit Notes (`CN-0041`, `CN-0042`, `CN-0043`) | ₹1,19,350.00 |
| Northstar Bank Closing Balance (`2026-11-30`) | ₹18,60,750.55 |
| Coastal Bank Closing Balance (`2026-11-30`) | ₹8,75,850.00 |
| Friday Vendor Payment Run (`2026-12-04`) | ₹8,28,700.00 |
| Northstar Post-Run Closing Balance (`2026-12-04`) | ₹10,32,050.55 |
| Northstar Minimum Cash Floor | ₹10,00,000.00 |
| **Buffer Above Minimum Floor** | **₹32,050.55** |
