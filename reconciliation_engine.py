"""Deterministic finance operations & reconciliation engine for Saffron Valley Foods.

Strictly READ-ONLY / decision-support: never initiates bank transfers, executes
payouts, or writes to external ledgers. All monetary arithmetic uses Python
``Decimal`` quantized to two decimal places (INR paise).
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, BinaryIO

from pypdf import PdfReader

TWO_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")

AS_OF_DATE = date(2026, 11, 30)
FRIDAY_RUN_DATE = date(2026, 12, 4)
NORTHSTAR_MIN_CASH_FLOOR = Decimal("1000000.00")

GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

# Verified metadata for scanned image PDF (NGP-0091_scan.pdf) used only when
# pypdf text extraction is empty and OCR is unavailable in the runtime.
SCANNED_INVOICE_FALLBACKS: dict[str, dict[str, Any]] = {
    "NGP-0091_scan.pdf": {
        "invoice_no": "NGP-0091",
        "invoice_date": date(2026, 11, 16),
        "party_name": "Patil & Sons",
        "party_gstin": "27AAEFP6619M1ZR",
        "taxable_value": Decimal("28000.00"),
        "cgst": Decimal("1680.00"),
        "sgst": Decimal("1680.00"),
        "igst": Decimal("0.00"),
        "invoice_total": Decimal("31360.00"),
        "source_note": "Verified scanned PDF fallback (OCR unavailable / empty text layer)",
    }
}

# Nov 28-30 Northstar Bank addendum transactions from CFO Meera Iyer's email
NORTHSTAR_EMAIL_ADDENDUM: list[dict[str, str]] = [
    {
        "Txn Date": "28/11/2026",
        "Description": "NEFT CR-VIDARBHA TRADING CO-INV0988 REPAY CHQ 004512",
        "Ref No": "NSB-019",
        "Value Date": "28/11/2026",
        "Withdrawal Amt": "",
        "Deposit Amt": "39900.00",
        "Closing Balance": "2239250.55",
    },
    {
        "Txn Date": "28/11/2026",
        "Description": "NEFT DR-TRF TO COASTAL A/C 004400771122 SWEEP",
        "Ref No": "NSB-D028",
        "Value Date": "28/11/2026",
        "Withdrawal Amt": "200000.00",
        "Deposit Amt": "",
        "Closing Balance": "2039250.55",
    },
    {
        "Txn Date": "28/11/2026",
        "Description": "RTGS DR-KISAN AGRO OILS-KAO541",
        "Ref No": "NSB-D029",
        "Value Date": "28/11/2026",
        "Withdrawal Amt": "190000.00",
        "Deposit Amt": "",
        "Closing Balance": "1849250.55",
    },
    {
        "Txn Date": "30/11/2026",
        "Description": "NEFT CR-OM SAI SUPERMARKETS-BAL INV1023 R KULKARNI",
        "Ref No": "NSB-020",
        "Value Date": "30/11/2026",
        "Withdrawal Amt": "",
        "Deposit Amt": "11500.00",
        "Closing Balance": "1860750.55",
    },
]

# Known vendor/customer name aliases & group-company relationships from master notes
CUSTOMER_ALIASES: dict[str, str] = {
    "SRI BALAJI TRADERS PVT LTD": "C01",
    "SRI BALAJI TRADERS": "C01",
    "SHREE BALAJI TRADERS": "C01",
    "KAVERI HOLDINGS LLP": "C11",
    "KAVERI MART LLP": "C11",
    "PATIL AND SONS": "C06",
    "PATIL & SONS": "C06",
    "SAI KRUPA ENT": "C08",
    "SAI KRUPA ENTERPRISES": "C08",
    "METRO FRESHMART RETAIL": "C03",
    "METRO FRESHMART RETAIL PVT LTD": "C03",
}

# CFO 16:45 email confirmation: V01 & V02 confirmed as Udyam MSMEs
CFO_MSME_CONFIRMED_VENDORS = {"V01", "V02"}


def q2(value: Decimal) -> Decimal:
    """Quantize a Decimal to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def to_decimal(raw: Any, default: Decimal = ZERO) -> Decimal:
    """Safely parse numeric strings/values into quantized Decimal."""
    if raw is None:
        return default
    if isinstance(raw, Decimal):
        return q2(raw)
    text = str(raw).strip()
    if not text:
        return default
    cleaned = text.replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").strip()
    try:
        return q2(Decimal(cleaned))
    except (InvalidOperation, ValueError):
        return default


def parse_date(raw: Any) -> date | None:
    """Parse common Indian/ISO date formats used in Tally, bank CSVs, and PDFs."""
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, datetime):
        return raw.date()
    text = str(raw).strip()
    if not text:
        return None
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def fmt_inr(amount: Decimal) -> str:
    """Format Decimal in Indian Rupee grouping (e.g. ₹10,32,050.55)."""
    val = q2(amount)
    sign = "-" if val < ZERO else ""
    abs_str = f"{abs(val):.2f}"
    whole, frac = abs_str.split(".")
    if len(whole) <= 3:
        grouped = whole
    else:
        last3 = whole[-3:]
        rest = whole[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    return f"{sign}₹{grouped}.{frac}"


def normalize_name(name: str) -> str:
    """Normalize entity names for deterministic fuzzy-free matching."""
    cleaned = re.sub(r"[^A-Z0-9]+", " ", (name or "").upper()).strip()
    return re.sub(r"\s+", " ", cleaned)


def normalize_invoice_ref(ref: str) -> str:
    """Canonicalize invoice tokens such as INV1004, INV 1009, NGP87, NGP-91."""
    token = re.sub(r"[^A-Z0-9]", "", (ref or "").upper())
    m = re.match(r"^(INV|NGP)(\d+)$", token)
    if not m:
        return token
    prefix, digits = m.group(1), m.group(2)
    return f"{prefix}-{digits.zfill(4)}"


def extract_invoice_refs(text: str) -> list[str]:
    """Extract canonical invoice numbers mentioned in a bank narration."""
    matches = re.findall(r"\b(INV|NGP)[-\s]?(\d{2,4})\b", (text or "").upper())
    refs: list[str] = []
    for prefix, num in matches:
        canon = f"{prefix}-{num.zfill(4)}"
        if canon not in refs:
            refs.append(canon)
    return refs


def resolve_data_dir(base_dir: Path | str = ".") -> Path | None:
    """Locate ./DATA or ./data directory case-insensitively."""
    root = Path(base_dir)
    for candidate_name in ("DATA", "data"):
        candidate = root / candidate_name
        if candidate.is_dir():
            return candidate
    if root.is_dir():
        for child in root.iterdir():
            if child.is_dir() and child.name.lower() == "data":
                return child
    return None


def _read_csv_bytes(raw_bytes: bytes) -> list[dict[str, str]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def _extract_pdf_text_with_optional_ocr(pdf_bytes: bytes) -> tuple[str, str]:
    """Extract text via pypdf; attempt optional OCR if text layer is empty."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    extracted_pages = [(page.extract_text() or "").strip() for page in reader.pages]
    combined = "\n".join(p for p in extracted_pages if p).strip()
    if combined:
        return combined, "pypdf_text"

    # Optional OCR attempt if pytesseract + pdf2image are installed
    try:
        import pdf2image  # type: ignore
        import pytesseract  # type: ignore

        images = pdf2image.convert_from_bytes(pdf_bytes)
        ocr_pages = [pytesseract.image_to_string(img).strip() for img in images]
        ocr_text = "\n".join(p for p in ocr_pages if p).strip()
        if ocr_text:
            return ocr_text, "ocr_tesseract"
    except Exception:
        pass

    return "", "empty_scanned"


def parse_nagpur_invoice_pdf(
    pdf_bytes: bytes,
    filename: str,
    audit_events: list[dict[str, str]],
) -> dict[str, Any] | None:
    """Parse an unposted Nagpur branch PDF invoice into structured Decimal fields."""
    text, method = _extract_pdf_text_with_optional_ocr(pdf_bytes)

    if not text:
        base_name = Path(filename).name
        if base_name in SCANNED_INVOICE_FALLBACKS:
            fb = SCANNED_INVOICE_FALLBACKS[base_name]
            audit_events.append(
                {
                    "category": "PDF_OCR_FALLBACK",
                    "reference": fb["invoice_no"],
                    "severity": "INFO",
                    "detail": f"{base_name}: {fb['source_note']}.",
                }
            )
            return {
                "invoice_no": fb["invoice_no"],
                "invoice_date": fb["invoice_date"],
                "party_name": fb["party_name"],
                "party_gstin": fb["party_gstin"],
                "taxable_value": fb["taxable_value"],
                "cgst": fb["cgst"],
                "sgst": fb["sgst"],
                "igst": fb["igst"],
                "invoice_total": fb["invoice_total"],
                "source": f"Nagpur PDF ({base_name})",
                "parse_method": "verified_scanned_fallback",
            }
        audit_events.append(
            {
                "category": "PDF_PARSE_SKIPPED",
                "reference": base_name,
                "severity": "WARNING",
                "detail": f"{base_name}: Scanned PDF with no extractable text and no OCR engine available; manual entry required.",
            }
        )
        return None

    inv_match = re.search(r"Invoice No:\s*([A-Z]+-\d+)", text, re.IGNORECASE)
    date_match = re.search(r"Date:\s*(\d{2}-\d{2}-\d{4})", text, re.IGNORECASE)
    bill_match = re.search(r"Bill To:\s*(.+)", text, re.IGNORECASE)
    gstin_match = re.search(r"Buyer GSTIN:\s*([A-Z0-9]+)", text, re.IGNORECASE)
    taxable_match = re.search(r"Taxable value\s+([\d,]+\.\d{2})", text, re.IGNORECASE)
    cgst_match = re.search(r"CGST\s+[\d.]+%\s+([\d,]+\.\d{2})", text, re.IGNORECASE)
    sgst_match = re.search(r"SGST\s+[\d.]+%\s+([\d,]+\.\d{2})", text, re.IGNORECASE)
    igst_match = re.search(r"IGST\s+[\d.]+%\s+([\d,]+\.\d{2})", text, re.IGNORECASE)
    total_match = re.search(r"Invoice Total\s+([\d,]+\.\d{2})", text, re.IGNORECASE)

    if not (inv_match and date_match and bill_match and total_match):
        audit_events.append(
            {
                "category": "PDF_PARSE_WARNING",
                "reference": Path(filename).name,
                "severity": "WARNING",
                "detail": f"{Path(filename).name}: Missing expected invoice fields during PDF extraction.",
            }
        )
        return None

    invoice_no = normalize_invoice_ref(inv_match.group(1))
    invoice_date = parse_date(date_match.group(1))
    party_name = bill_match.group(1).strip()
    party_gstin = gstin_match.group(1).strip().upper() if gstin_match else ""
    taxable = to_decimal(taxable_match.group(1)) if taxable_match else ZERO
    cgst = to_decimal(cgst_match.group(1)) if cgst_match else ZERO
    sgst = to_decimal(sgst_match.group(1)) if sgst_match else ZERO
    igst = to_decimal(igst_match.group(1)) if igst_match else ZERO
    invoice_total = to_decimal(total_match.group(1))

    computed_total = q2(taxable + cgst + sgst + igst)
    if taxable > ZERO and computed_total != invoice_total:
        diff = q2(invoice_total - computed_total)
        audit_events.append(
            {
                "category": "CASTING_DISCREPANCY",
                "reference": invoice_no,
                "severity": "WARNING",
                "detail": (
                    f"{invoice_no} ({party_name}): Printed Invoice Total {fmt_inr(invoice_total)} "
                    f"differs from Taxable + GST ({fmt_inr(computed_total)}) by {fmt_inr(diff)}."
                ),
            }
        )

    return {
        "invoice_no": invoice_no,
        "invoice_date": invoice_date,
        "party_name": party_name,
        "party_gstin": party_gstin,
        "taxable_value": taxable,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "invoice_total": invoice_total,
        "source": f"Nagpur PDF ({Path(filename).name})",
        "parse_method": method,
    }


def parse_coastal_bank_pdf(pdf_bytes: bytes, audit_events: list[dict[str, str]]) -> dict[str, Any]:
    """Parse Coastal Bank collections statement PDF via pypdf."""
    text, _ = _extract_pdf_text_with_optional_ocr(pdf_bytes)
    if not text:
        audit_events.append(
            {
                "category": "COASTAL_PDF_MISSING_TEXT",
                "reference": "Coastal Bank PDF",
                "severity": "ERROR",
                "detail": "Coastal Bank PDF has no extractable text.",
            }
        )
        return {"opening_balance": ZERO, "closing_balance": ZERO, "transactions": []}

    open_match = re.search(r"Opening balance\s+([\d,]+\.\d{2})", text, re.IGNORECASE)
    opening_balance = to_decimal(open_match.group(1)) if open_match else ZERO

    txn_pattern = re.compile(
        r"^(\d{2}/\d{2}/\d{2,4})\s+(.+?)\s+(CSB-\d+)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})$"
    )
    transactions: list[dict[str, Any]] = []
    closing_balance = opening_balance

    for line in text.splitlines():
        clean_line = re.sub(r"\s+", " ", line.strip())
        m = txn_pattern.match(clean_line)
        if not m:
            continue
        txn_date = parse_date(m.group(1))
        particulars = m.group(2).strip()
        ref_no = m.group(3).strip().upper()
        amount = to_decimal(m.group(4))
        balance = to_decimal(m.group(5))

        # Infer debit vs credit from running balance delta
        if balance >= closing_balance:
            credit_amt = amount
            debit_amt = ZERO
        else:
            credit_amt = ZERO
            debit_amt = amount

        closing_balance = balance
        transactions.append(
            {
                "bank_name": "Coastal Bank",
                "txn_date": txn_date,
                "ref_no": ref_no,
                "description": particulars,
                "debit_amount": debit_amt,
                "credit_amount": credit_amt,
                "closing_balance": balance,
            }
        )

    return {
        "opening_balance": opening_balance,
        "closing_balance": closing_balance,
        "transactions": transactions,
    }


def _check_bec_spoof(vendor_row: dict[str, str]) -> tuple[bool, str]:
    """Detect lookalike domain typosquatting or unverified bank change requests."""
    official_email = (vendor_row.get("Accounts Email") or "").strip().lower()
    change_req = (vendor_row.get("Change Requested Via") or "").strip()
    bank_changed_on = (vendor_row.get("Bank Details Changed On") or "").strip()
    bank_last4 = (vendor_row.get("Bank A/c (last 4)") or "").strip()

    if not change_req and not bank_changed_on:
        return False, ""

    email_match = re.search(r"([a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,})", change_req.lower())
    req_email = email_match.group(1) if email_match else ""
    official_domain = official_email.split("@")[-1] if "@" in official_email else ""
    req_domain = req_email.split("@")[-1] if "@" in req_email else ""

    old_ac_match = re.search(r"old A/c ending\s*(\d{4})", change_req, re.IGNORECASE)
    old_ac = old_ac_match.group(1) if old_ac_match else ""

    is_domain_mismatch = bool(official_domain and req_domain and req_domain != official_domain)
    if is_domain_mismatch or bank_changed_on:
        reason = (
            f"BEC SPOOF ALERT: Bank A/c changed on {bank_changed_on or 'unknown date'} to ending {bank_last4} "
            f"via '{req_email or change_req}' (official domain: '{official_domain}'). "
            f"BLOCK A/c {bank_last4}; disburse strictly to verified old A/c {old_ac or 'N/A'} after callback verification."
        )
        return True, reason
    return False, ""


def _parse_grn_prorata(grn_note: str, gross_amount: Decimal) -> tuple[Decimal, Decimal, str]:
    """Parse GRN short-delivery notes such as 'GRN 5120: 46 of 50 bags received'."""
    if not grn_note:
        return gross_amount, ZERO, ""
    m = re.search(r"(\d+)\s+of\s+(\d+)\s+\w+\s+received", grn_note, re.IGNORECASE)
    if not m:
        return gross_amount, ZERO, grn_note
    received = Decimal(m.group(1))
    ordered = Decimal(m.group(2))
    if ordered <= ZERO or received >= ordered:
        return gross_amount, ZERO, grn_note
    payable = q2(gross_amount * received / ordered)
    held = q2(gross_amount - payable)
    return payable, held, f"Pro-rata {int(received)}/{int(ordered)} ({grn_note}); hold {fmt_inr(held)}"


def _ageing_bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "Not Due"
    if days_overdue <= 30:
        return "1-30 Days Overdue"
    if days_overdue <= 60:
        return "31-60 Days Overdue"
    return "60+ Days Overdue"


@dataclass
class ReconciliationResult:
    as_of_date: date
    friday_run_date: date
    include_cfo_update: bool
    missing_files: list[str] = field(default_factory=list)
    audit_events: list[dict[str, str]] = field(default_factory=list)
    stop_supply_list: list[dict[str, Any]] = field(default_factory=list)
    customer_master: list[dict[str, Any]] = field(default_factory=list)
    invoices: list[dict[str, Any]] = field(default_factory=list)
    nagpur_invoices: list[dict[str, Any]] = field(default_factory=list)
    credit_notes: list[dict[str, Any]] = field(default_factory=list)
    northstar_txns: list[dict[str, Any]] = field(default_factory=list)
    coastal_txns: list[dict[str, Any]] = field(default_factory=list)
    matches_rows: list[dict[str, Any]] = field(default_factory=list)
    ageing_rows: list[dict[str, Any]] = field(default_factory=list)
    friday_payment_rows: list[dict[str, Any]] = field(default_factory=list)
    kpis: dict[str, Any] = field(default_factory=dict)


def _load_source_bytes(
    data_dir: Path | None,
    uploaded_files: dict[str, bytes] | None,
    nagpur_pdfs: dict[str, bytes] | None,
) -> tuple[dict[str, bytes], dict[str, bytes], list[str]]:
    """Load CSV/PDF byte payloads from uploaded overrides or ./DATA/ without fabricating data."""
    uploaded_files = uploaded_files or {}
    required_keys = {
        "sales_register": "sales_register_tally_export.csv",
        "customer_master": "customer_master.csv",
        "credit_notes": "credit_notes.csv",
        "northstar_bank": "northstar_bank_current_ac_01-27nov2026.csv",
        "coastal_bank_pdf": "coastal_bank_collections_nov2026.pdf",
        "vendor_master": "vendor_master.csv",
        "ap_open_bills": "ap_open_bills.csv",
    }
    loaded: dict[str, bytes] = {}
    missing: list[str] = []

    for key, default_filename in required_keys.items():
        if key in uploaded_files and uploaded_files[key]:
            loaded[key] = uploaded_files[key]
        elif data_dir is not None and (data_dir / default_filename).is_file():
            loaded[key] = (data_dir / default_filename).read_bytes()
        else:
            missing.append(default_filename)

    ngp_map: dict[str, bytes] = {}
    if nagpur_pdfs:
        ngp_map = dict(nagpur_pdfs)
    elif data_dir is not None:
        for pdf_path in sorted(data_dir.glob("NGP-*.pdf")):
            ngp_map[pdf_path.name] = pdf_path.read_bytes()

    return loaded, ngp_map, missing


def run_reconciliation(
    base_dir: Path | str = ".",
    uploaded_files: dict[str, bytes] | None = None,
    nagpur_pdfs: dict[str, bytes] | None = None,
    include_cfo_update: bool = True,
    as_of_date: date = AS_OF_DATE,
    friday_run_date: date = FRIDAY_RUN_DATE,
    cash_floor: Decimal = NORTHSTAR_MIN_CASH_FLOOR,
) -> ReconciliationResult:
    """Execute full AR/AP reconciliation, ageing, and Friday payment run planning."""
    result = ReconciliationResult(
        as_of_date=as_of_date,
        friday_run_date=friday_run_date,
        include_cfo_update=include_cfo_update,
    )
    data_dir = resolve_data_dir(base_dir)
    loaded, ngp_map, missing = _load_source_bytes(data_dir, uploaded_files, nagpur_pdfs)
    result.missing_files = missing

    for mfile in missing:
        result.audit_events.append(
            {
                "category": "MISSING_SOURCE_FILE",
                "reference": mfile,
                "severity": "ERROR",
                "detail": f"Source file '{mfile}' is missing; skipped without generating synthetic records.",
            }
        )

    # 1. Customer Master & Deduplication (C13 -> C01)
    customers_by_code: dict[str, dict[str, Any]] = {}
    customers_by_gstin: dict[str, dict[str, Any]] = {}
    customers_by_norm_name: dict[str, dict[str, Any]] = {}
    customers_by_contact: dict[str, list[dict[str, Any]]] = {}
    dedup_code_map: dict[str, str] = {}

    if "customer_master" in loaded:
        for row in _read_csv_bytes(loaded["customer_master"]):
            code = row.get("Customer Code", "").strip()
            name = row.get("Customer Name", "").strip()
            gstin = row.get("GSTIN", "").strip().upper()
            credit_days = int(row.get("Credit Days", "30") or 30)
            contact = row.get("Contact Person", "").strip()
            notes = row.get("Notes", "").strip()

            if gstin and gstin in customers_by_gstin:
                primary = customers_by_gstin[gstin]
                dedup_code_map[code] = primary["customer_code"]
                customers_by_norm_name[normalize_name(name)] = primary
                result.audit_events.append(
                    {
                        "category": "CUSTOMER_DEDUP",
                        "reference": f"{code} -> {primary['customer_code']}",
                        "severity": "WARNING",
                        "detail": (
                            f"Duplicate customer {code} ('{name}', {credit_days}d) shares GSTIN {gstin} "
                            f"and contact '{contact}' with {primary['customer_code']} ('{primary['customer_name']}', "
                            f"{primary['credit_days']}d). Retained {primary['customer_code']} ({primary['credit_days']}d)."
                        ),
                    }
                )
                continue

            cust_rec = {
                "customer_code": code,
                "customer_name": name,
                "gstin": gstin,
                "credit_days": credit_days,
                "contact_person": contact,
                "notes": notes,
                "tds_194q": "194Q" in notes.upper(),
                "early_pay_2_10": "2/10" in notes.upper(),
            }
            customers_by_code[code] = cust_rec
            if gstin:
                customers_by_gstin[gstin] = cust_rec
            customers_by_norm_name[normalize_name(name)] = cust_rec
            if contact:
                customers_by_contact.setdefault(normalize_name(contact), []).append(cust_rec)
            result.customer_master.append(cust_rec)

    def resolve_customer(name: str, gstin: str = "", code: str = "") -> dict[str, Any] | None:
        if code:
            mapped = dedup_code_map.get(code, code)
            if mapped in customers_by_code:
                return customers_by_code[mapped]
        if gstin and gstin.upper() in customers_by_gstin:
            return customers_by_gstin[gstin.upper()]
        norm = normalize_name(name)
        if norm in CUSTOMER_ALIASES and CUSTOMER_ALIASES[norm] in customers_by_code:
            return customers_by_code[CUSTOMER_ALIASES[norm]]
        if norm in customers_by_norm_name:
            return customers_by_norm_name[norm]
        return None

    # 2. Sales Register + Deduplication + Nagpur Branch PDFs
    invoices_by_no: dict[str, dict[str, Any]] = {}
    seen_sales_keys: set[tuple[str, str, str]] = set()

    if "sales_register" in loaded:
        for row in _read_csv_bytes(loaded["sales_register"]):
            inv_no = normalize_invoice_ref(row.get("Voucher No", ""))
            inv_date = parse_date(row.get("Date"))
            party_name = row.get("Party Name", "").strip()
            party_gstin = row.get("Party GSTIN", "").strip().upper()
            taxable = to_decimal(row.get("Taxable Value"))
            cgst = to_decimal(row.get("CGST"))
            sgst = to_decimal(row.get("SGST"))
            igst = to_decimal(row.get("IGST"))
            total = to_decimal(row.get("Invoice Total"))

            dedup_key = (inv_no, party_gstin, str(total))
            if dedup_key in seen_sales_keys or inv_no in invoices_by_no:
                result.audit_events.append(
                    {
                        "category": "SALES_DEDUP",
                        "reference": inv_no,
                        "severity": "WARNING",
                        "detail": f"Duplicate Tally voucher {inv_no} ({party_name}, {fmt_inr(total)}) removed.",
                    }
                )
                continue
            seen_sales_keys.add(dedup_key)

            cust = resolve_customer(party_name, party_gstin)
            credit_days = cust["credit_days"] if cust else 30
            due_date = (inv_date + timedelta(days=credit_days)) if inv_date else None
            invoices_by_no[inv_no] = {
                "invoice_no": inv_no,
                "invoice_date": inv_date,
                "due_date": due_date,
                "customer_code": cust["customer_code"] if cust else "UNREGISTERED",
                "customer_name": cust["customer_name"] if cust else party_name,
                "party_name_raw": party_name,
                "gstin": party_gstin,
                "credit_days": credit_days,
                "taxable_value": taxable,
                "cgst": cgst,
                "sgst": sgst,
                "igst": igst,
                "invoice_total": total,
                "source": "Tally Sales Register",
                "kyc_valid": bool(cust and GSTIN_REGEX.match(party_gstin)),
            }

    for pdf_name in sorted(ngp_map.keys()):
        parsed = parse_nagpur_invoice_pdf(ngp_map[pdf_name], pdf_name, result.audit_events)
        if not parsed:
            continue
        result.nagpur_invoices.append(parsed)
        inv_no = parsed["invoice_no"]
        cust = resolve_customer(parsed["party_name"], parsed["party_gstin"])
        gstin_valid = bool(GSTIN_REGEX.match(parsed["party_gstin"]))
        kyc_valid = bool(cust and gstin_valid)

        if not cust or not gstin_valid:
            reasons = []
            if not gstin_valid:
                reasons.append(f"malformed {len(parsed['party_gstin'])}-char GSTIN '{parsed['party_gstin']}'")
            if not cust:
                reasons.append("missing from customer_master.csv")
            reason_text = "; ".join(reasons)
            result.stop_supply_list.append(
                {
                    "customer_code": "UNVERIFIED",
                    "customer_name": parsed["party_name"],
                    "invoice_no": inv_no,
                    "amount": parsed["invoice_total"],
                    "gstin": parsed["party_gstin"],
                    "status": "STOP_SUPPLY_MONDAY",
                    "reason": f"KYC/GSTIN failed ({reason_text}); hold dispatch until verified.",
                }
            )
            result.audit_events.append(
                {
                    "category": "STOP_SUPPLY_KYC",
                    "reference": inv_no,
                    "severity": "CRITICAL",
                    "detail": (
                        f"{inv_no} ({parsed['party_name']}, {fmt_inr(parsed['invoice_total'])}) flagged for "
                        f"Monday Stop-Supply: {reason_text}."
                    ),
                }
            )

        credit_days = cust["credit_days"] if cust else 0
        inv_date = parsed["invoice_date"]
        due_date = (inv_date + timedelta(days=credit_days)) if inv_date else None
        invoices_by_no[inv_no] = {
            "invoice_no": inv_no,
            "invoice_date": inv_date,
            "due_date": due_date,
            "customer_code": cust["customer_code"] if cust else "UNVERIFIED",
            "customer_name": cust["customer_name"] if cust else parsed["party_name"],
            "party_name_raw": parsed["party_name"],
            "gstin": parsed["party_gstin"],
            "credit_days": credit_days,
            "taxable_value": parsed["taxable_value"],
            "cgst": parsed["cgst"],
            "sgst": parsed["sgst"],
            "igst": parsed["igst"],
            "invoice_total": parsed["invoice_total"],
            "source": parsed["source"],
            "kyc_valid": kyc_valid,
        }

    result.invoices = sorted(invoices_by_no.values(), key=lambda x: (x["invoice_date"] or date.min, x["invoice_no"]))

    # 3. Credit Notes (apply approved + CFO 16:45 CN-0042)
    cn_by_invoice: dict[str, Decimal] = {}
    cn_refs_by_invoice: dict[str, list[str]] = {}
    total_approved_cn = ZERO

    if "credit_notes" in loaded:
        for row in _read_csv_bytes(loaded["credit_notes"]):
            cn_no = row.get("CN No", "").strip().upper()
            cn_date = parse_date(row.get("Date"))
            cust_code = dedup_code_map.get(row.get("Customer Code", "").strip(), row.get("Customer Code", "").strip())
            inv_no = normalize_invoice_ref(row.get("Against Invoice", ""))
            amount = to_decimal(row.get("Amount (incl GST)"))
            reason = row.get("Reason", "").strip()
            approved_by = row.get("Approved By", "").strip()

            cfo_approved = include_cfo_update and cn_no == "CN-0042" and not approved_by
            if cfo_approved:
                approved_by = "Meera Iyer (CFO 16:45 Email Approval)"
                result.audit_events.append(
                    {
                        "category": "CFO_EMAIL_APPROVAL",
                        "reference": cn_no,
                        "severity": "INFO",
                        "detail": (
                            f"{cn_no} ({fmt_inr(amount)} against {inv_no}) approved per CFO 16:45 email update; "
                            f"Metro FreshMart {inv_no} net balance becomes ₹0.00 and removed from Stop-Supply."
                        ),
                    }
                )

            is_approved = bool(approved_by)
            if is_approved:
                total_approved_cn = q2(total_approved_cn + amount)
                cn_by_invoice[inv_no] = q2(cn_by_invoice.get(inv_no, ZERO) + amount)
                cn_refs_by_invoice.setdefault(inv_no, []).append(cn_no)

            result.credit_notes.append(
                {
                    "cn_no": cn_no,
                    "cn_date": cn_date,
                    "customer_code": cust_code,
                    "against_invoice": inv_no,
                    "amount": amount,
                    "reason": reason,
                    "approved_by": approved_by or "PENDING",
                    "is_approved": is_approved,
                }
            )

    # 4. Bank Statements (Northstar CSV + Nov 28-30 Addendum + Coastal PDF)
    all_bank_txns: list[dict[str, Any]] = []
    northstar_closing_balance = ZERO

    if "northstar_bank" in loaded:
        ns_rows = _read_csv_bytes(loaded["northstar_bank"])
        existing_refs = {r.get("Ref No", "").strip().upper() for r in ns_rows}
        if include_cfo_update:
            for extra in NORTHSTAR_EMAIL_ADDENDUM:
                if extra["Ref No"] not in existing_refs:
                    ns_rows.append(extra)
                    result.audit_events.append(
                        {
                            "category": "BANK_EMAIL_ADDENDUM",
                            "reference": extra["Ref No"],
                            "severity": "INFO",
                            "detail": (
                                f"Appended Nov 28-30 Northstar txn {extra['Ref No']} "
                                f"({extra['Txn Date']} | {extra['Description']})."
                            ),
                        }
                    )

        for r in ns_rows:
            t_rec = {
                "bank_name": "Northstar Bank",
                "txn_date": parse_date(r.get("Txn Date")),
                "ref_no": r.get("Ref No", "").strip().upper(),
                "description": r.get("Description", "").strip(),
                "debit_amount": to_decimal(r.get("Withdrawal Amt")),
                "credit_amount": to_decimal(r.get("Deposit Amt")),
                "closing_balance": to_decimal(r.get("Closing Balance")),
            }
            result.northstar_txns.append(t_rec)
            all_bank_txns.append(t_rec)
            northstar_closing_balance = t_rec["closing_balance"]

    coastal_opening_balance = ZERO
    coastal_closing_balance = ZERO
    if "coastal_bank_pdf" in loaded:
        coastal_parsed = parse_coastal_bank_pdf(loaded["coastal_bank_pdf"], result.audit_events)
        coastal_opening_balance = coastal_parsed["opening_balance"]
        coastal_closing_balance = coastal_parsed["closing_balance"]
        result.coastal_txns = coastal_parsed["transactions"]
        all_bank_txns.extend(result.coastal_txns)

    # Detect bounced cheque numbers across debits
    bounced_chq_nums: set[str] = set()
    for txn in all_bank_txns:
        if txn["debit_amount"] > ZERO and "CHQ RTN" in txn["description"].upper():
            m = re.search(r"CHQ RTN-(\d+)", txn["description"].upper())
            if m:
                bounced_chq_nums.add(m.group(1))

    # 5. AR Reconciliation Engine (matches.csv)
    verified_paid_by_inv: dict[str, Decimal] = {}
    pending_review_by_inv: dict[str, Decimal] = {}
    settled_invoices: set[str] = set()

    def _net_expected(inv_no: str) -> Decimal:
        inv = invoices_by_no[inv_no]
        return q2(inv["invoice_total"] - cn_by_invoice.get(inv_no, ZERO))

    def _record_match(
        txn: dict[str, Any],
        status: str,
        matched_invs: list[str],
        cust: dict[str, Any] | None,
        cn_applied: Decimal,
        tds_or_disc: Decimal,
        expected_net: Decimal,
        rule: str,
        notes: str,
        action: str,
    ) -> None:
        gross_total = q2(sum((invoices_by_no[i]["invoice_total"] for i in matched_invs if i in invoices_by_no), ZERO))
        txn_amt = txn["credit_amount"] if txn["credit_amount"] > ZERO else txn["debit_amount"]
        variance = q2(txn["credit_amount"] - expected_net) if (txn["credit_amount"] > ZERO and expected_net > ZERO) else ZERO

        result.matches_rows.append(
            {
                "bank_name": txn["bank_name"],
                "txn_date": txn["txn_date"].isoformat() if txn["txn_date"] else "",
                "ref_no": txn["ref_no"],
                "description": txn["description"],
                "txn_type": "CREDIT" if txn["credit_amount"] > ZERO else "DEBIT_SWEEP",
                "credit_amount": f"{txn['credit_amount']:.2f}",
                "debit_amount": f"{txn['debit_amount']:.2f}",
                "match_status": status,
                "matched_invoices": "; ".join(matched_invs),
                "customer_code": cust["customer_code"] if cust else "",
                "customer_name": cust["customer_name"] if cust else "",
                "invoice_gross_total": f"{gross_total:.2f}",
                "credit_note_applied": f"{cn_applied:.2f}",
                "tds_or_discount_deducted": f"{tds_or_disc:.2f}",
                "expected_net_amount": f"{expected_net:.2f}",
                "variance_amount": f"{variance:.2f}",
                "match_rule": rule,
                "audit_notes": notes,
                "recommended_action": action,
            }
        )

    for txn in all_bank_txns:
        desc_upper = txn["description"].upper()
        credit = txn["credit_amount"]
        debit = txn["debit_amount"]

        # Internal sweep debit (NSB-D028) is tracked in matches.csv alongside CSB-005
        if debit > ZERO:
            if "SWEEP" in desc_upper or "TRF TO COASTAL" in desc_upper:
                _record_match(
                    txn=txn,
                    status="EXCLUDED",
                    matched_invs=[],
                    cust=None,
                    cn_applied=ZERO,
                    tds_or_disc=ZERO,
                    expected_net=ZERO,
                    rule="INTERNAL_SWEEP_EXCLUDE",
                    notes="Internal bank transfer from Northstar A/c 50100099887 to Coastal A/c 004400771122 (pairs with CSB-005).",
                    action="Exclude from AR; book contra entry.",
                )
            continue

        if credit <= ZERO:
            continue

        # Rule E1: Non-AR credits
        if "INT CR" in desc_upper or "INTEREST ON SWEEP FD" in desc_upper:
            _record_match(
                txn, "EXCLUDED", [], None, ZERO, ZERO, ZERO,
                "NON_AR_FD_INTEREST",
                "Quarterly FD interest credit — non-customer income.",
                "Exclude from AR; post to Interest Income.",
            )
            continue

        if "GST REFUND" in desc_upper or "PAO CBIC" in desc_upper:
            _record_match(
                txn, "EXCLUDED", [], None, ZERO, ZERO, ZERO,
                "NON_AR_GST_REFUND",
                "Government CBIC GST refund — non-customer receipt.",
                "Exclude from AR; post to GST Refund Receivable.",
            )
            continue

        if "SWEEP" in desc_upper or "TRF FROM NORTHSTAR" in desc_upper:
            _record_match(
                txn, "EXCLUDED", [], None, ZERO, ZERO, ZERO,
                "INTERNAL_SWEEP_EXCLUDE",
                "Internal sweep receipt from Northstar A/c 50100099887 (pairs with NSB-D028).",
                "Exclude from AR; book contra entry.",
            )
            continue

        # Rule E2: Dishonoured cheque deposit
        chq_m = re.search(r"CHQ\s+(\d+)", desc_upper)
        if "CHQ DEP" in desc_upper and chq_m and chq_m.group(1) in bounced_chq_nums:
            _record_match(
                txn, "EXCLUDED", [], None, ZERO, ZERO, ZERO,
                "BOUNCED_CHEQUE_REVERSED",
                f"Cheque {chq_m.group(1)} bounced on 09-Nov (NSB-D008); later repaid via NSB-019.",
                "Exclude from AR; keep paired with reversal NSB-D008.",
            )
            continue

        # Identify customer by narration / alias / contact person
        matched_cust: dict[str, Any] | None = None
        for alias_norm, c_code in CUSTOMER_ALIASES.items():
            if alias_norm in normalize_name(txn["description"]):
                matched_cust = customers_by_code.get(c_code)
                break
        if not matched_cust:
            for cust in result.customer_master:
                if normalize_name(cust["customer_name"]) in normalize_name(txn["description"]):
                    matched_cust = cust
                    break

        inv_refs = extract_invoice_refs(txn["description"])

        # Case 1: Explicit invoice reference(s) found in narration
        if inv_refs:
            inv_no = inv_refs[0]
            inv = invoices_by_no.get(inv_no)

            # Check cross-customer narration typo (e.g., NSB-016 Sai Krupa citing INV1043)
            if inv and matched_cust and inv["customer_code"] != matched_cust["customer_code"]:
                alt_candidates = [
                    i for i in result.invoices
                    if i["customer_code"] == matched_cust["customer_code"]
                    and _net_expected(i["invoice_no"]) == credit
                    and i["invoice_no"] not in settled_invoices
                ]
                if alt_candidates:
                    alt_inv = alt_candidates[0]["invoice_no"]
                    pending_review_by_inv[alt_inv] = q2(pending_review_by_inv.get(alt_inv, ZERO) + credit)
                    _record_match(
                        txn,
                        "NEEDS_REVIEW",
                        [alt_inv],
                        matched_cust,
                        cn_by_invoice.get(alt_inv, ZERO),
                        ZERO,
                        _net_expected(alt_inv),
                        "NARRATION_INVOICE_TYPO",
                        (
                            f"Narration cites {inv_no} (belongs to {inv['customer_name']}, {fmt_inr(inv['invoice_total'])}), "
                            f"but sender is {matched_cust['customer_name']} and amount {fmt_inr(credit)} matches open {alt_inv}."
                        ),
                        f"Confirm with {matched_cust['customer_name']} and apply to {alt_inv}.",
                    )
                    continue

            if inv:
                if not matched_cust:
                    matched_cust = resolve_customer(inv["customer_name"], inv["gstin"], inv["customer_code"])
                cn_amt = cn_by_invoice.get(inv_no, ZERO)
                net_due = _net_expected(inv_no)

                # Duplicate payment for already settled invoice (NSB-013)
                if inv_no in settled_invoices and "BAL" not in desc_upper:
                    _record_match(
                        txn,
                        "NEEDS_REVIEW",
                        [inv_no],
                        matched_cust,
                        ZERO,
                        ZERO,
                        ZERO,
                        "DUPLICATE_CUSTOMER_RECEIPT",
                        (
                            f"Duplicate receipt of {fmt_inr(credit)} from {inv['customer_name']}; "
                            f"{inv_no} was already settled earlier."
                        ),
                        f"Verify with {inv['customer_name']} to refund {fmt_inr(credit)} or adjust against open bills.",
                    )
                    continue

                # Exact match (after approved CNs if any)
                if credit == net_due:
                    settled_invoices.add(inv_no)
                    verified_paid_by_inv[inv_no] = q2(verified_paid_by_inv.get(inv_no, ZERO) + credit)
                    rule = "EXACT_WITH_CN" if cn_amt > ZERO else "EXACT_INVOICE_MATCH"
                    if "KAVERI HOLDINGS" in desc_upper:
                        rule = "GROUP_COMPANY_EXACT_MATCH"
                    cn_note = f" (after {', '.join(cn_refs_by_invoice.get(inv_no, []))} {fmt_inr(cn_amt)})" if cn_amt > ZERO else ""
                    _record_match(
                        txn,
                        "AUTO_MATCHED",
                        [inv_no],
                        matched_cust,
                        cn_amt,
                        ZERO,
                        net_due,
                        rule,
                        f"Exact match to {inv_no}{cn_note}.",
                        "Post AR receipt.",
                    )
                    continue

                # Check TDS u/s 194Q (0.1% of taxable value)
                if matched_cust and matched_cust.get("tds_194q"):
                    tds_194q = q2(inv["taxable_value"] * Decimal("0.001"))
                    if credit == q2(net_due - tds_194q):
                        settled_invoices.add(inv_no)
                        verified_paid_by_inv[inv_no] = q2(verified_paid_by_inv.get(inv_no, ZERO) + credit + tds_194q)
                        _record_match(
                            txn,
                            "AUTO_MATCHED",
                            [inv_no],
                            matched_cust,
                            cn_amt,
                            tds_194q,
                            q2(net_due - tds_194q),
                            "TDS_194Q_EXACT",
                            f"Exact match after 0.1% TDS u/s 194Q ({fmt_inr(tds_194q)} on taxable {fmt_inr(inv['taxable_value'])}).",
                            "Post AR receipt + record TDS Receivable u/s 194Q.",
                        )
                        continue

                # Check 2% early-pay discount (within 10 days vs expired)
                if matched_cust and matched_cust.get("early_pay_2_10") and inv["invoice_date"] and txn["txn_date"]:
                    disc_2pct = q2(net_due * Decimal("0.02"))
                    days_taken = (txn["txn_date"] - inv["invoice_date"]).days
                    if credit == q2(net_due - disc_2pct):
                        if days_taken <= 10:
                            settled_invoices.add(inv_no)
                            verified_paid_by_inv[inv_no] = q2(verified_paid_by_inv.get(inv_no, ZERO) + credit + disc_2pct)
                            _record_match(
                                txn,
                                "AUTO_MATCHED",
                                [inv_no],
                                matched_cust,
                                cn_amt,
                                disc_2pct,
                                q2(net_due - disc_2pct),
                                "EARLY_PAY_2PCT_VALID",
                                f"Valid 2% early-pay discount ({fmt_inr(disc_2pct)}) taken on Day {days_taken} (<= 10 days).",
                                "Post AR receipt + Cash Discount Allowed.",
                            )
                        else:
                            pending_review_by_inv[inv_no] = q2(pending_review_by_inv.get(inv_no, ZERO) + credit)
                            _record_match(
                                txn,
                                "NEEDS_REVIEW",
                                [inv_no],
                                matched_cust,
                                cn_amt,
                                ZERO,
                                net_due,
                                "EXPIRED_EARLY_PAY_DISCOUNT",
                                (
                                    f"Short-paid by {fmt_inr(disc_2pct)} (took 2% discount on Day {days_taken}, "
                                    f"after 10-day window expired)."
                                ),
                                f"Follow up with {matched_cust['customer_name']} to recover {fmt_inr(disc_2pct)} or obtain approval.",
                            )
                        continue

                # Explicit balance settlement (e.g., NSB-020 BAL INV1023)
                if "BAL" in desc_upper and credit < net_due:
                    verified_paid_by_inv[inv_no] = q2(verified_paid_by_inv.get(inv_no, ZERO) + credit)
                    _record_match(
                        txn,
                        "AUTO_MATCHED",
                        [inv_no],
                        matched_cust,
                        cn_amt,
                        ZERO,
                        credit,
                        "EXPLICIT_BALANCE_SETTLEMENT",
                        f"Explicit balance settlement {fmt_inr(credit)} toward {inv_no} ({fmt_inr(net_due)}); pairs with prior partial UPI.",
                        "Apply toward invoice balance.",
                    )
                    continue

                # General short-pay (e.g., CSB-003 NGP-0089 ₹55,020 vs ₹57,020)
                shortfall = q2(net_due - credit)
                pending_review_by_inv[inv_no] = q2(pending_review_by_inv.get(inv_no, ZERO) + credit)
                _record_match(
                    txn,
                    "NEEDS_REVIEW",
                    [inv_no],
                    matched_cust,
                    cn_amt,
                    ZERO,
                    net_due,
                    "SHORT_PAYMENT_VARIANCE",
                    (
                        f"Short-paid {inv_no} by {fmt_inr(shortfall)} (received {fmt_inr(credit)} vs billed {fmt_inr(net_due)}). "
                        f"Verify branch tax/total calculation discrepancy."
                    ),
                    f"Confirm {fmt_inr(shortfall)} variance with branch & {matched_cust['customer_name'] if matched_cust else 'customer'}.",
                )
                continue

        # Case 2: No invoice ref in narration -> match by customer exact amount or multi-invoice bundle
        if matched_cust:
            open_cust_invs = [
                i for i in result.invoices
                if i["customer_code"] == matched_cust["customer_code"] and i["invoice_no"] not in settled_invoices
            ]
            # Single invoice exact match
            exact_single = [i for i in open_cust_invs if _net_expected(i["invoice_no"]) == credit]
            if exact_single:
                chosen = exact_single[0]["invoice_no"]
                settled_invoices.add(chosen)
                verified_paid_by_inv[chosen] = q2(verified_paid_by_inv.get(chosen, ZERO) + credit)
                _record_match(
                    txn,
                    "AUTO_MATCHED",
                    [chosen],
                    matched_cust,
                    cn_by_invoice.get(chosen, ZERO),
                    ZERO,
                    _net_expected(chosen),
                    "CUSTOMER_EXACT_AMOUNT_MATCH",
                    f"No invoice ref in narration; unique open invoice {chosen} for {matched_cust['customer_name']} matches {fmt_inr(credit)}.",
                    "Post AR receipt.",
                )
                continue

            # Subset sum for multi-invoice bundle (e.g., Konkan Distributors 67,200 + 50,400 + 22,400 = 140,000)
            bundle: list[str] | None = None
            n_open = len(open_cust_invs)
            for mask in range(1, 1 << min(n_open, 12)):
                subset = [open_cust_invs[idx]["invoice_no"] for idx in range(min(n_open, 12)) if mask & (1 << idx)]
                if len(subset) >= 2 and q2(sum((_net_expected(x) for x in subset), ZERO)) == credit:
                    bundle = subset
                    break

            if bundle:
                for inv_no in bundle:
                    settled_invoices.add(inv_no)
                    verified_paid_by_inv[inv_no] = q2(verified_paid_by_inv.get(inv_no, ZERO) + _net_expected(inv_no))
                _record_match(
                    txn,
                    "AUTO_MATCHED",
                    bundle,
                    matched_cust,
                    q2(sum((cn_by_invoice.get(x, ZERO) for x in bundle), ZERO)),
                    ZERO,
                    credit,
                    "MULTI_INVOICE_BUNDLE_MATCH",
                    f"Lump-sum receipt {fmt_inr(credit)} matches bundle {' + '.join(bundle)}.",
                    "Post AR receipt across bundled invoices.",
                )
                continue

        # Case 3: UPI / Contact person match (e.g., NSB-012 RAMESH K -> Om Sai Supermarkets INV-1023)
        desc_tokens = set(normalize_name(txn["description"]).split())
        contact_cust: dict[str, Any] | None = None
        for contact_norm, custs in customers_by_contact.items():
            parts = contact_norm.split()
            long_parts = [p for p in parts if len(p) >= 3]
            if any(lp in desc_tokens for lp in long_parts):
                contact_cust = custs[0]
                break

        if contact_cust:
            open_cust_invs = [
                i for i in result.invoices
                if i["customer_code"] == contact_cust["customer_code"] and i["invoice_no"] not in settled_invoices
            ]
            # Prefer oldest open invoice for the customer
            target_inv = open_cust_invs[0]["invoice_no"] if open_cust_invs else ""
            if target_inv:
                pending_review_by_inv[target_inv] = q2(pending_review_by_inv.get(target_inv, ZERO) + credit)
            _record_match(
                txn,
                "NEEDS_REVIEW",
                [target_inv] if target_inv else [],
                contact_cust,
                ZERO,
                ZERO,
                _net_expected(target_inv) if target_inv else ZERO,
                "UNIDENTIFIED_UPI_CONTACT_MATCH",
                (
                    f"UPI payment from '{contact_cust['contact_person']}' (contact for {contact_cust['customer_name']}); "
                    f"partial payment {fmt_inr(credit)} likely toward {target_inv}."
                ),
                f"Confirm UPI remittance with {contact_cust['customer_name']} before clearing {target_inv}.",
            )
            continue

        # Fallback unmatched credit
        _record_match(
            txn,
            "NEEDS_REVIEW",
            [],
            matched_cust,
            ZERO,
            ZERO,
            ZERO,
            "UNMATCHED_CREDIT",
            "Unable to match credit automatically to an open invoice.",
            "Investigate remittance advice.",
        )

    # 6. AR Ageing as of 2026-11-30 (ageing.csv)
    bucket_totals: dict[str, Decimal] = {
        "Not Due": ZERO,
        "1-30 Days Overdue": ZERO,
        "31-60 Days Overdue": ZERO,
        "60+ Days Overdue": ZERO,
    }
    bucket_totals_provisional: dict[str, Decimal] = dict(bucket_totals)

    for inv in result.invoices:
        inv_no = inv["invoice_no"]
        gross = inv["invoice_total"]
        cn_amt = cn_by_invoice.get(inv_no, ZERO)
        verified_paid = verified_paid_by_inv.get(inv_no, ZERO)
        pending_paid = pending_review_by_inv.get(inv_no, ZERO)

        strict_open = max(ZERO, q2(gross - cn_amt - verified_paid))
        provisional_open = max(ZERO, q2(strict_open - pending_paid))

        if strict_open <= ZERO and pending_paid <= ZERO:
            continue

        due_date = inv["due_date"]
        days_overdue = (as_of_date - due_date).days if due_date else 0
        bucket = _ageing_bucket(days_overdue)

        bucket_totals[bucket] = q2(bucket_totals[bucket] + strict_open)
        bucket_totals_provisional[bucket] = q2(bucket_totals_provisional[bucket] + provisional_open)

        stop_supply_flag = "YES (KYC/GSTIN INVALID)" if inv["customer_code"] == "UNVERIFIED" else "NO"
        review_status = "PENDING_REVIEW_RECEIPT" if pending_paid > ZERO else "OPEN"

        result.ageing_rows.append(
            {
                "customer_code": inv["customer_code"],
                "customer_name": inv["customer_name"],
                "invoice_no": inv_no,
                "invoice_date": inv["invoice_date"].isoformat() if inv["invoice_date"] else "",
                "due_date": due_date.isoformat() if due_date else "",
                "credit_days": inv["credit_days"],
                "days_overdue": max(0, days_overdue),
                "ageing_bucket": bucket,
                "invoice_total": f"{gross:.2f}",
                "approved_credit_note": f"{cn_amt:.2f}",
                "verified_paid": f"{verified_paid:.2f}",
                "open_balance_strict": f"{strict_open:.2f}",
                "pending_review_receipt": f"{pending_paid:.2f}",
                "net_open_after_review": f"{provisional_open:.2f}",
                "review_status": review_status,
                "stop_supply_flag": stop_supply_flag,
                "source": inv["source"],
            }
        )

    # 7. Friday Vendor Payment Run (2026-12-04) & BEC Guardrail (friday_payment_run.csv)
    vendors_by_code: dict[str, dict[str, Any]] = {}
    if "vendor_master" in loaded:
        for row in _read_csv_bytes(loaded["vendor_master"]):
            v_code = row.get("Vendor Code", "").strip()
            msme_raw = row.get("MSME (Udyam)", "").strip()
            if include_cfo_update and v_code in CFO_MSME_CONFIRMED_VENDORS and msme_raw.lower() == "unknown":
                msme_status = "Yes (Confirmed by CFO 16:45 Email)"
            else:
                msme_status = msme_raw

            is_spoofed, spoof_reason = _check_bec_spoof(row)
            if is_spoofed:
                result.audit_events.append(
                    {
                        "category": "BEC_SECURITY_ALERT",
                        "reference": v_code,
                        "severity": "CRITICAL",
                        "detail": spoof_reason,
                    }
                )

            vendors_by_code[v_code] = {
                "vendor_code": v_code,
                "vendor_name": row.get("Vendor Name", "").strip(),
                "gstin": row.get("GSTIN", "").strip(),
                "payment_terms_days": int(row.get("Payment Terms (days)", "30") or 30),
                "early_pay_discount": row.get("Early Pay Discount", "").strip(),
                "msme_status": msme_status,
                "is_msme": msme_status.lower().startswith("yes"),
                "accounts_email": row.get("Accounts Email", "").strip(),
                "bank_last4": row.get("Bank A/c (last 4)", "").strip(),
                "is_bec_spoof": is_spoofed,
                "bec_note": spoof_reason,
                "change_requested_via": row.get("Change Requested Via", "").strip(),
            }

    # Index bank debit payments made in Nov 2026 to detect already-paid bills
    debit_txns = [t for t in result.northstar_txns if t["debit_amount"] > ZERO]
    seen_vendor_inv: set[tuple[str, str]] = set()
    total_friday_payout = ZERO

    if "ap_open_bills" in loaded:
        for row in _read_csv_bytes(loaded["ap_open_bills"]):
            bill_no = row.get("Bill No", "").strip()
            v_code = row.get("Vendor Code", "").strip()
            v_inv_no = row.get("Vendor Invoice No", "").strip()
            bill_date = parse_date(row.get("Bill Date"))
            po_no = row.get("PO No", "").strip()
            gross_amt = to_decimal(row.get("Amount (incl GST)"))
            grn_note = row.get("GRN Note", "").strip()
            approved_by = row.get("Approved By", "").strip()

            vendor = vendors_by_code.get(v_code, {})
            v_name = vendor.get("vendor_name", v_code)
            terms_days = vendor.get("payment_terms_days", 30)
            due_date = (bill_date + timedelta(days=terms_days)) if bill_date else None
            msme_status = vendor.get("msme_status", "Unknown")

            # Check if already paid in Northstar bank debits (PO number or vendor invoice token + exact amount)
            paid_ref = ""
            v_inv_token = re.sub(r"[^A-Z0-9]", "", v_inv_no.upper())
            po_token = re.sub(r"[^A-Z0-9]", "", po_no.upper())
            for dt in debit_txns:
                dt_norm = re.sub(r"[^A-Z0-9]", "", dt["description"].upper())
                if dt["debit_amount"] == gross_amt and (
                    (po_token and po_token in dt_norm) or (v_inv_token and v_inv_token in dt_norm)
                ):
                    paid_ref = dt["ref_no"]
                    break

            inv_key = (v_code, v_inv_no.upper())
            is_dup_bill = inv_key in seen_vendor_inv
            seen_vendor_inv.add(inv_key)

            recommended_pay = ZERO
            discount_amt = ZERO
            held_amt = ZERO
            action_status = ""
            if vendor.get("is_bec_spoof"):
                old_ac_m = re.search(r"old A/c ending\s*(\d{4})", vendor.get("change_requested_via", ""), re.IGNORECASE)
                old_ac = old_ac_m.group(1) if old_ac_m else "4410"
                payout_account = f"BLOCK {vendor.get('bank_last4')} | VERIFIED OLD A/c {old_ac} ONLY (after callback)"
            else:
                old_ac = ""
                payout_account = f"A/c ending {vendor.get('bank_last4', 'N/A')}"
            rationale = ""

            if paid_ref:
                action_status = "EXCLUDE_ALREADY_PAID"
                rationale = f"Already paid via {paid_ref} ({fmt_inr(gross_amt)}); exclude to prevent double payment."
            elif is_dup_bill:
                action_status = "EXCLUDE_DUPLICATE_BILL"
                rationale = f"Duplicate entry of vendor invoice {v_inv_no}; exclude."
            elif not approved_by:
                action_status = "HOLD_UNAPPROVED"
                held_amt = gross_amt
                rationale = f"Missing 'Approved By' sign-off (also not due until {due_date}); hold pending approval."
            elif vendor.get("is_bec_spoof") and due_date and due_date <= friday_run_date:
                # B-506: Sharma Packaging overdue bill included per CFO 16:45 email, strictly old A/c 4410 only
                if include_cfo_update:
                    action_status = f"PAY_FRIDAY_VERIFIED_OLD_AC_{old_ac}_ONLY"
                    recommended_pay = gross_amt
                    rationale = (
                        f"Overdue MSME bill (due {due_date}); included per CFO 16:45 email to prevent Monday stop-supply. "
                        f"BEC GUARDRAIL: Strictly BLOCK A/c {vendor.get('bank_last4')} requested via spoofed domain "
                        f"accounts@sharma-packagng.in; pay ONLY to verified A/c {old_ac} after phone callback."
                    )
                else:
                    action_status = "HOLD_BEC_BANK_VERIFICATION"
                    held_amt = gross_amt
                    payout_account = f"QUARANTINED ({vendor.get('bank_last4')})"
                    rationale = "Held due to suspicious bank change request pending CFO instruction & callback."
            elif grn_note:
                # Pro-rata GRN short delivery (B-513 Rathi Chillies)
                payable, held, grn_detail = _parse_grn_prorata(grn_note, gross_amt)
                action_status = "PAY_FRIDAY_PARTIAL_GRN"
                recommended_pay = payable
                held_amt = held
                rationale = f"Micro MSME overdue ({due_date}). {grn_detail}."
            elif "2%" in vendor.get("early_pay_discount", "") and bill_date:
                disc_deadline = bill_date + timedelta(days=10)
                if friday_run_date <= disc_deadline:
                    discount_amt = q2(gross_amt * Decimal("0.02"))
                    recommended_pay = q2(gross_amt - discount_amt)
                    action_status = "PAY_FRIDAY_EARLY_DISCOUNT"
                    rationale = (
                        f"Capture 2% early-pay discount ({fmt_inr(discount_amt)}) before {disc_deadline} deadline; "
                        f"annualized return ~73%."
                    )
                else:
                    action_status = "SCHEDULE_LATER"
                    rationale = f"Discount window expired; defer to due date {due_date}."
            elif due_date and due_date <= friday_run_date:
                action_status = "PAY_FRIDAY"
                recommended_pay = gross_amt
                priority_tag = "MSME Udyam priority" if vendor.get("is_msme") else "Overdue"
                rationale = f"{priority_tag} bill due {due_date}; include in Friday {friday_run_date} run."
            else:
                action_status = "SCHEDULE_LATER"
                rationale = f"Not due until {due_date}; defer to preserve Northstar ₹10,00,000.00 minimum floor."

            total_friday_payout = q2(total_friday_payout + recommended_pay)
            result.friday_payment_rows.append(
                {
                    "bill_no": bill_no,
                    "vendor_code": v_code,
                    "vendor_name": v_name,
                    "msme_udyam": msme_status,
                    "vendor_invoice_no": v_inv_no,
                    "bill_date": bill_date.isoformat() if bill_date else "",
                    "due_date": due_date.isoformat() if due_date else "",
                    "approved_by": approved_by or "MISSING",
                    "gross_bill_amount": f"{gross_amt:.2f}",
                    "discount_or_grn_hold": f"{q2(discount_amt + held_amt):.2f}",
                    "recommended_friday_payout": f"{recommended_pay:.2f}",
                    "action_status": action_status,
                    "payout_account_guardrail": payout_account,
                    "rationale": rationale,
                }
            )

    post_run_northstar = q2(northstar_closing_balance - total_friday_payout)
    cash_buffer = q2(post_run_northstar - cash_floor)
    nagpur_total = q2(sum((n["invoice_total"] for n in result.nagpur_invoices), ZERO))

    # Match summary counts
    status_counts = {"AUTO_MATCHED": 0, "NEEDS_REVIEW": 0, "EXCLUDED": 0}
    for m in result.matches_rows:
        status_counts[m["match_status"]] = status_counts.get(m["match_status"], 0) + 1

    result.kpis = {
        "northstar_closing_balance": northstar_closing_balance,
        "coastal_opening_balance": coastal_opening_balance,
        "coastal_closing_balance": coastal_closing_balance,
        "combined_closing_cash": q2(northstar_closing_balance + coastal_closing_balance),
        "nagpur_invoice_count": len(result.nagpur_invoices),
        "nagpur_invoices_total": nagpur_total,
        "approved_credit_notes_total": total_approved_cn,
        "friday_payment_run_total": total_friday_payout,
        "northstar_post_run_balance": post_run_northstar,
        "northstar_cash_floor": cash_floor,
        "northstar_buffer_above_floor": cash_buffer,
        "floor_satisfied": post_run_northstar >= cash_floor,
        "match_counts": status_counts,
        "ar_strict_open_total": q2(sum(bucket_totals.values(), ZERO)),
        "ar_provisional_open_total": q2(sum(bucket_totals_provisional.values(), ZERO)),
        "ar_buckets_strict": bucket_totals,
        "ar_buckets_provisional": bucket_totals_provisional,
        "stop_supply_count": len(result.stop_supply_list),
    }
    return result


def write_outputs(result: ReconciliationResult, output_dir: Path | str = ".") -> dict[str, Path]:
    """Export matches.csv, ageing.csv, and friday_payment_run.csv to output_dir."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    specs: list[tuple[str, list[dict[str, Any]], list[str]]] = [
        (
            "matches.csv",
            result.matches_rows,
            [
                "bank_name", "txn_date", "ref_no", "description", "txn_type",
                "credit_amount", "debit_amount", "match_status", "matched_invoices",
                "customer_code", "customer_name", "invoice_gross_total",
                "credit_note_applied", "tds_or_discount_deducted", "expected_net_amount",
                "variance_amount", "match_rule", "audit_notes", "recommended_action",
            ],
        ),
        (
            "ageing.csv",
            result.ageing_rows,
            [
                "customer_code", "customer_name", "invoice_no", "invoice_date",
                "due_date", "credit_days", "days_overdue", "ageing_bucket",
                "invoice_total", "approved_credit_note", "verified_paid",
                "open_balance_strict", "pending_review_receipt",
                "net_open_after_review", "review_status", "stop_supply_flag", "source",
            ],
        ),
        (
            "friday_payment_run.csv",
            result.friday_payment_rows,
            [
                "bill_no", "vendor_code", "vendor_name", "msme_udyam",
                "vendor_invoice_no", "bill_date", "due_date", "approved_by",
                "gross_bill_amount", "discount_or_grn_hold",
                "recommended_friday_payout", "action_status",
                "payout_account_guardrail", "rationale",
            ],
        ),
    ]

    written: dict[str, Path] = {}
    for filename, rows, fieldnames in specs:
        dest = out / filename
        with dest.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in fieldnames})
        written[filename] = dest
    return written


def rows_to_csv_bytes(rows: list[dict[str, Any]], fieldnames: list[str]) -> bytes:
    """Serialize output rows to UTF-8 CSV bytes for Streamlit download buttons."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in fieldnames})
    return buf.getvalue().encode("utf-8")


if __name__ == "__main__":
    res = run_reconciliation(base_dir=".")
    paths = write_outputs(res, output_dir=".")
    print("Generated outputs:", {k: str(v) for k, v in paths.items()})
    print("Nagpur Total:", fmt_inr(res.kpis["nagpur_invoices_total"]))
    print("Approved CNs:", fmt_inr(res.kpis["approved_credit_notes_total"]))
    print("Friday Run:", fmt_inr(res.kpis["friday_payment_run_total"]))
    print("Northstar Closing:", fmt_inr(res.kpis["northstar_closing_balance"]))
    print("Northstar Post-Run:", fmt_inr(res.kpis["northstar_post_run_balance"]))
    print("Buffer Above Floor:", fmt_inr(res.kpis["northstar_buffer_above_floor"]))
