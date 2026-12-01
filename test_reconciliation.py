"""Automated verification suite for Saffron Valley Foods finance reconciliation."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from reconciliation_engine import (
    AS_OF_DATE,
    FRIDAY_RUN_DATE,
    NORTHSTAR_MIN_CASH_FLOOR,
    ZERO,
    run_reconciliation,
    write_outputs,
)


@pytest.fixture(scope="module")
def nov_result():
    return run_reconciliation(
        base_dir=Path("."),
        include_cfo_update=True,
        as_of_date=AS_OF_DATE,
        friday_run_date=FRIDAY_RUN_DATE,
        cash_floor=NORTHSTAR_MIN_CASH_FLOOR,
    )


def test_mandatory_financial_totals(nov_result):
    kpis = nov_result.kpis
    assert kpis["nagpur_invoice_count"] == 4
    assert kpis["nagpur_invoices_total"] == Decimal("155580.00")
    assert kpis["approved_credit_notes_total"] == Decimal("119350.00")
    assert kpis["friday_payment_run_total"] == Decimal("828700.00")
    assert kpis["northstar_closing_balance"] == Decimal("1860750.55")
    assert kpis["northstar_post_run_balance"] == Decimal("1032050.55")
    assert kpis["northstar_cash_floor"] == Decimal("1000000.00")
    assert kpis["northstar_buffer_above_floor"] == Decimal("32050.55")
    assert kpis["floor_satisfied"] is True


def test_deduplication_and_nagpur_scan_fields(nov_result):
    inv_nos = [inv["invoice_no"] for inv in nov_result.invoices]
    # INV-1027 must appear exactly once after deduplication
    assert inv_nos.count("INV-1027") == 1
    assert len(inv_nos) == 35  # 31 deduplicated Tally + 4 Nagpur PDFs

    # Customer master deduplicated C13 into C01 (30 days)
    cust_codes = [c["customer_code"] for c in nov_result.customer_master]
    assert "C01" in cust_codes
    assert "C13" not in cust_codes
    c01 = next(c for c in nov_result.customer_master if c["customer_code"] == "C01")
    assert c01["credit_days"] == 30

    # NGP-0091 scanned PDF exact verified fields
    ngp91 = next(i for i in nov_result.invoices if i["invoice_no"] == "NGP-0091")
    assert ngp91["party_name_raw"] == "Patil & Sons"
    assert ngp91["gstin"] == "27AAEFP6619M1ZR"
    assert ngp91["taxable_value"] == Decimal("28000.00")
    assert ngp91["cgst"] == Decimal("1680.00")
    assert ngp91["sgst"] == Decimal("1680.00")
    assert ngp91["invoice_total"] == Decimal("31360.00")


def test_stop_supply_and_metro_freshmart_clearance(nov_result):
    # Wardha Kirana Stores NGP-0090 flagged on Stop-Supply list
    stop_invs = {s["invoice_no"]: s for s in nov_result.stop_supply_list}
    assert "NGP-0090" in stop_invs
    assert stop_invs["NGP-0090"]["amount"] == Decimal("21000.00")
    assert stop_invs["NGP-0090"]["gstin"] == "27AABFW1234K1Z"

    # Metro FreshMart INV-0995 is settled to 0.00 and absent from open ageing
    open_invs = {r["invoice_no"] for r in nov_result.ageing_rows}
    assert "INV-0995" not in open_invs


def test_reconciliation_classifications(nov_result):
    by_ref = {r["ref_no"]: r for r in nov_result.matches_rows}

    excluded = {"NSB-005", "NSB-006", "NSB-018", "NSB-D028", "CSB-005"}
    auto_matched = {
        "NSB-001", "NSB-002", "NSB-004", "NSB-007", "NSB-008", "NSB-009",
        "NSB-010", "NSB-011", "NSB-014", "NSB-015", "NSB-017", "NSB-019",
        "NSB-020", "CSB-001", "CSB-002", "CSB-004", "CSB-006",
    }
    needs_review = {"NSB-003", "NSB-012", "NSB-013", "NSB-016", "CSB-003"}

    for ref in excluded:
        assert by_ref[ref]["match_status"] == "EXCLUDED", ref
    for ref in auto_matched:
        assert by_ref[ref]["match_status"] == "AUTO_MATCHED", ref
    for ref in needs_review:
        assert by_ref[ref]["match_status"] == "NEEDS_REVIEW", ref

    assert by_ref["NSB-008"]["matched_invoices"] == "INV-1007; INV-1008; INV-1033"
    assert by_ref["NSB-009"]["tds_or_discount_deducted"] == "250.00"
    assert by_ref["CSB-006"]["tds_or_discount_deducted"] == "180.00"
    assert by_ref["NSB-012"]["matched_invoices"] == "INV-1023"
    assert by_ref["NSB-016"]["matched_invoices"] == "INV-1034"


def test_friday_payment_run_and_bec_guardrail(nov_result):
    by_bill = {r["bill_no"]: r for r in nov_result.friday_payment_rows}

    assert by_bill["B-503"]["action_status"] == "EXCLUDE_ALREADY_PAID"
    assert by_bill["B-512"]["action_status"] == "EXCLUDE_ALREADY_PAID"
    assert by_bill["B-509"]["action_status"] == "EXCLUDE_DUPLICATE_BILL"
    assert by_bill["B-510"]["action_status"] == "HOLD_UNAPPROVED"
    assert by_bill["B-514"]["action_status"] == "SCHEDULE_LATER"

    # B-506 BEC Security Guardrail
    assert by_bill["B-506"]["action_status"] == "PAY_FRIDAY_VERIFIED_OLD_AC_4410_ONLY"
    assert by_bill["B-506"]["recommended_friday_payout"] == "164000.00"
    assert "BLOCK 9921" in by_bill["B-506"]["payout_account_guardrail"]
    assert "4410" in by_bill["B-506"]["payout_account_guardrail"]

    # MSMEs & pro-rata / discount payouts
    assert "CFO 16:45" in by_bill["B-511"]["msme_udyam"]
    assert by_bill["B-511"]["recommended_friday_payout"] == "318000.00"
    assert by_bill["B-513"]["recommended_friday_payout"] == "69000.00"
    assert by_bill["B-515"]["recommended_friday_payout"] == "235200.00"
    assert by_bill["B-508"]["recommended_friday_payout"] == "42500.00"


def test_missing_files_handled_without_fabrication(tmp_path):
    empty_res = run_reconciliation(base_dir=tmp_path)
    assert len(empty_res.missing_files) == 7
    assert empty_res.invoices == []
    assert empty_res.matches_rows == []
    assert empty_res.friday_payment_rows == []
    assert empty_res.kpis["friday_payment_run_total"] == ZERO


def test_csv_export_generation(nov_result, tmp_path):
    written = write_outputs(nov_result, output_dir=tmp_path)
    assert set(written.keys()) == {"matches.csv", "ageing.csv", "friday_payment_run.csv"}
    for path in written.values():
        assert path.is_file() and path.stat().st_size > 0
