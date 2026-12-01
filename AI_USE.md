# AI Use & Verification Disclosure

## Role of AI Assistance
AI coding assistance was used to design and implement the reconciliation engine ([reconciliation_engine.py](reconciliation_engine.py)), Streamlit dashboard ([app.py](app.py)), automated test suite ([test_reconciliation.py](test_reconciliation.py)), and documentation ([README.md](README.md), [DECISIONS.md](DECISIONS.md)).

## Determinism, Auditability & Safeguards
1. **Zero LLM Calls on Financial Numbers:** All ingestion, matching, GST/TDS/discount math, ageing buckets, and liquidity checks execute deterministically in Python using `Decimal` arithmetic (`ROUND_HALF_UP` to 2 decimal places). No LLM generates or modifies ledger figures at runtime.
2. **Source Verification & No Synthetic Data:** Every input file in `./DATA/` (CSVs and PDFs) was inspected directly. When an uploaded file is missing, the engine reports missing files explicitly rather than fabricating records.
3. **Scanned PDF Handling (`NGP-0091_scan.pdf`):** `pypdf` confirmed no embedded text layer. The parser attempts OCR if installed and falls back cleanly to the human-verified invoice fields (`NGP-0091`, `Patil & Sons`, `27AAEFP6619M1ZR`, `₹31,360.00`), logging the parse method in the audit trail.
4. **Read-Only / Security Controls:** The dashboard is strictly read-only decision support. BEC domain typosquatting (`accounts@sharma-packagng.in` -> A/c `9921`) is quarantined programmatically, and no automated payment execution exists.
5. **Automated Verification:** All mandatory totals, reconciliation states, deduplication rules, BEC guardrails, and cash floor buffers are verified by `pytest` in [test_reconciliation.py](test_reconciliation.py).
