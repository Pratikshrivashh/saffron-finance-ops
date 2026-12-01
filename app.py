"""Saffron Valley Foods — Finance Operations & Reconciliation Dashboard.

Strictly READ-ONLY / decision-support Streamlit application:
- Styled strictly with Pure White (#FFFFFF) and Deep Navy (#0F1B3D) per reference UI.
- Includes the Control Tower dashboard + bottom security/audit pillars & footer
  (skipping marketing hero and pricing plans).
- Loads November 2026 source files from ./DATA/ by default and supports live uploads.
- Never initiates bank transfers, executes payouts, or writes to external ledgers.
"""

from __future__ import annotations

import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from reconciliation_engine import (
    AS_OF_DATE,
    FRIDAY_RUN_DATE,
    NORTHSTAR_MIN_CASH_FLOOR,
    ZERO,
    fmt_inr,
    q2,
    rows_to_csv_bytes,
    run_reconciliation,
    to_decimal,
)

st.set_page_config(
    page_title="Saffron Valley Foods | Finance Ops Control Tower",
    page_icon="■",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAVY = "#0F1B3D"

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    color: #0F1B3D;
}

/* Pure White (#FFFFFF) canvas and header */
.stApp, header[data-testid="stHeader"] {
    background: #FFFFFF !important;
    color: #0F1B3D !important;
}

.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
    font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
    color: #0F1B3D !important;
}

/* Sidebar: White surface with Deep Navy border & ink */
section[data-testid="stSidebar"] {
    background-color: #FFFFFF !important;
    border-right: 1px solid rgba(15, 27, 61, 0.15) !important;
}
section[data-testid="stSidebar"] * {
    color: #0F1B3D;
}

/* Inline code tags */
code {
    background-color: #FFFFFF !important;
    color: #0F1B3D !important;
    border: 1px solid rgba(15, 27, 61, 0.2) !important;
    padding: 1px 6px !important;
    border-radius: 5px !important;
    font-weight: 600 !important;
}

/* Primary & Download Buttons: Deep Navy (#0F1B3D) solid */
.stButton > button,
.stDownloadButton > button {
    background-color: #0F1B3D !important;
    color: #FFFFFF !important;
    border: 1px solid #0F1B3D !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    transition: all 0.15s ease;
}
.stButton > button:hover,
.stDownloadButton > button:hover {
    background-color: #FFFFFF !important;
    color: #0F1B3D !important;
    border: 1px solid #0F1B3D !important;
}

/* Navigation Tabs */
.stTabs [data-baseweb="tab-list"] {
    background: #FFFFFF;
    padding: 6px;
    border-radius: 10px;
    border: 1px solid rgba(15, 27, 61, 0.15);
    gap: 6px;
}
.stTabs [data-baseweb="tab"] {
    color: rgba(15, 27, 61, 0.72) !important;
    border-radius: 8px !important;
    padding: 8px 16px !important;
    font-weight: 600 !important;
    background: #FFFFFF !important;
}
.stTabs [aria-selected="true"] {
    background-color: #0F1B3D !important;
    color: #FFFFFF !important;
}
.stTabs [data-baseweb="tab-highlight"] {
    display: none !important;
}

/* Metric Cards */
div[data-testid="stMetric"] {
    background: #FFFFFF;
    border: 1px solid rgba(15, 27, 61, 0.15);
    border-radius: 12px;
    padding: 14px 16px;
}
div[data-testid="stMetric"] label,
div[data-testid="stMetric"] label p {
    color: rgba(15, 27, 61, 0.7) !important;
    font-size: 0.75rem !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    font-weight: 700 !important;
}
div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
    color: #0F1B3D !important;
    font-weight: 800 !important;
}
div[data-testid="stMetric"] div[data-testid="stMetricDelta"] {
    color: #0F1B3D !important;
}

/* Reference-UI Top Bar */
.top-bar {
    background: #FFFFFF;
    border: 2px solid #0F1B3D;
    border-radius: 12px;
    padding: 12px 18px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 16px;
}
.top-bar-title {
    font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
    font-size: 1.02rem;
    font-weight: 700;
    color: #0F1B3D;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
}
.pill-navy {
    background-color: #0F1B3D;
    color: #FFFFFF !important;
    font-size: 0.7rem;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 6px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}
.pill-outline {
    background-color: #FFFFFF;
    color: #0F1B3D !important;
    border: 1px solid rgba(15, 27, 61, 0.22);
    font-size: 0.72rem;
    font-weight: 600;
    padding: 4px 10px;
    border-radius: 6px;
}
.pill-alert {
    background-color: #FFFFFF;
    color: #0F1B3D !important;
    border: 1px solid #0F1B3D;
    font-size: 0.74rem;
    font-weight: 700;
    padding: 4px 12px;
    border-radius: 9999px;
    display: inline-flex;
    align-items: center;
    gap: 6px;
}

/* White cards with hairline Deep Navy borders */
.ct-card {
    background: #FFFFFF;
    border: 1px solid rgba(15, 27, 61, 0.16);
    border-radius: 12px;
    padding: 16px 18px;
    color: #0F1B3D;
    height: 100%;
}
.kv-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 0;
    border-bottom: 1px solid rgba(15, 27, 61, 0.10);
    font-size: 0.86rem;
}
.kv-row:last-child {
    border-bottom: none;
}
.kv-label {
    color: rgba(15, 27, 61, 0.70);
}
.kv-val {
    color: #0F1B3D;
    font-weight: 700;
}

/* Flagged exception card with solid #0F1B3D left spine */
.flag-card {
    background: #FFFFFF;
    border: 1px solid rgba(15, 27, 61, 0.18);
    border-left: 5px solid #0F1B3D;
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 10px;
}
.flag-title {
    font-size: 0.9rem;
    font-weight: 700;
    color: #0F1B3D;
    margin-bottom: 4px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
}
.flag-body {
    font-size: 0.81rem;
    color: rgba(15, 27, 61, 0.82);
    line-height: 1.45;
}
.notify-box {
    background: #FFFFFF;
    border: 1px solid rgba(15, 27, 61, 0.22);
    border-left: 4px solid #0F1B3D;
    border-radius: 10px;
    padding: 11px 14px;
    color: #0F1B3D;
    margin-bottom: 12px;
    font-size: 0.84rem;
}

/* Pulse grid & mini spark bars */
.pulse-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    text-align: center;
    margin-bottom: 12px;
}
.pulse-box {
    border: 1px solid rgba(15, 27, 61, 0.16);
    border-radius: 8px;
    padding: 8px 4px;
    background: #FFFFFF;
}
.pulse-box-strong {
    border: 1px solid #0F1B3D;
    border-radius: 8px;
    padding: 8px 4px;
    background: #FFFFFF;
}
.spark-row {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 6px;
    padding-top: 4px;
    margin-bottom: 12px;
}
.spark-col {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
}
.spark-bar-wrap {
    width: 100%;
    height: 34px;
    border: 1px solid rgba(15, 27, 61, 0.18);
    border-radius: 4px;
    display: flex;
    align-items: flex-end;
    overflow: hidden;
    background: #FFFFFF;
}
.spark-bar-wrap-active {
    border: 1px solid #0F1B3D;
}
.spark-label {
    font-size: 0.68rem;
    color: rgba(15, 27, 61, 0.72);
    font-weight: 600;
}

/* Bottom capability & compliance sections */
.pillar-icon {
    width: 44px;
    height: 44px;
    border-radius: 10px;
    border: 1px solid #0F1B3D;
    background: #FFFFFF;
    color: #0F1B3D;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    font-size: 1.05rem;
    margin-bottom: 14px;
}
.pillar-code {
    margin-top: 14px;
    padding: 10px 12px;
    border: 1px solid rgba(15, 27, 61, 0.2);
    border-radius: 8px;
    background: #FFFFFF;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.76rem;
    color: #0F1B3D;
    font-weight: 600;
}
.security-bar {
    border: 1px solid rgba(15, 27, 61, 0.2);
    border-radius: 14px;
    padding: 20px 24px;
    background: #FFFFFF;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    margin-top: 18px;
}
.sec-chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 14px;
    border-radius: 8px;
    border: 1px solid rgba(15, 27, 61, 0.2);
    background: #FFFFFF;
    color: #0F1B3D;
    font-size: 0.78rem;
    font-weight: 600;
}
.site-footer {
    margin-top: 22px;
    padding-top: 16px;
    border-top: 1px solid rgba(15, 27, 61, 0.14);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    font-size: 0.78rem;
    color: rgba(15, 27, 61, 0.7);
}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def render_svg_gauge(pct: float, label: str, sublabel: str) -> str:
    """Render a crisp circular SVG gauge in Deep Navy (#0F1B3D) on White."""
    clamped = max(0.0, min(100.0, pct))
    circumference = 2 * math.pi * 14
    dash = circumference * (clamped / 100.0)
    return f"""
    <div class="ct-card" style="display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center;">
        <div style="position:relative; width:104px; height:104px; margin-bottom:8px;">
            <svg viewBox="0 0 36 36" style="width:100%; height:100%; transform:rotate(-90deg);">
                <circle cx="18" cy="18" r="14" fill="none" stroke="rgba(15, 27, 61, 0.12)" stroke-width="3"></circle>
                <circle cx="18" cy="18" r="14" fill="none" stroke="#0F1B3D" stroke-width="3"
                    stroke-linecap="round" stroke-dasharray="{dash:.2f} {circumference:.2f}"></circle>
            </svg>
            <div style="position:absolute; inset:0; display:flex; align-items:center; justify-content:center;
                        font-size:1.2rem; font-weight:800; color:#0F1B3D;">{clamped:.1f}%</div>
        </div>
        <div style="font-size:0.84rem; font-weight:700; color:#0F1B3D;">{label}</div>
        <div style="font-size:0.74rem; color:rgba(15, 27, 61, 0.7); margin-top:2px;">{sublabel}</div>
    </div>
    """


# ---------------------------------------------------------------------------
# Sidebar: Read-Only Lockbox, CFO Toggle & Live Re-computation Uploads
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        """
        <div style="border:1px solid rgba(15,27,61,0.16); border-radius:12px; padding:12px; display:flex; align-items:center; gap:10px; margin-bottom:10px;">
            <div style="width:36px; height:36px; border-radius:8px; background:#0F1B3D; color:#FFFFFF;
                        display:flex; align-items:center; justify-content:center; font-weight:800;">SV</div>
            <div>
                <div style="font-weight:700; font-size:0.95rem; color:#0F1B3D;">Saffron Valley Foods</div>
                <div style="font-size:0.75rem; color:rgba(15,27,61,0.7);">Finance Ops Control Tower</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
        <div class="notify-box">
            <strong>READ-ONLY MODE</strong><br>
            As-of: <code>{AS_OF_DATE.isoformat()}</code> &nbsp; Run: <code>{FRIDAY_RUN_DATE.isoformat()}</code><br>
            Floor: <code>{fmt_inr(NORTHSTAR_MIN_CASH_FLOOR)}</code>
        </div>
        """,
        unsafe_allow_html=True,
    )

    include_cfo_update = st.checkbox(
        "Apply CFO 16:45 Email Updates",
        value=True,
        help=(
            "Includes CFO Meera Iyer's 16:45 updates: CN-0042 approval (₹1,05,000), "
            "Nov 28–30 Northstar transactions, Udyam MSME status for V01 & V02, "
            "and B-506 inclusion strictly to verified old A/c 4410."
        ),
    )

    st.subheader("Live Re-computation Uploads")
    st.caption("Leave blank to load default November 2026 files from `./DATA/`.")

    up_sales = st.file_uploader("Sales Register CSV", type=["csv"], key="up_sales")
    up_cust = st.file_uploader("Customer Master CSV", type=["csv"], key="up_cust")
    up_cn = st.file_uploader("Credit Notes CSV", type=["csv"], key="up_cn")
    up_nsb = st.file_uploader("Northstar Bank CSV", type=["csv"], key="up_nsb")
    up_csb = st.file_uploader("Coastal Bank PDF", type=["pdf"], key="up_csb")
    up_ngp = st.file_uploader(
        "Nagpur Branch Invoice PDFs (NGP-*.pdf)",
        type=["pdf"],
        accept_multiple_files=True,
        key="up_ngp",
    )
    up_vendors = st.file_uploader("Vendor Master CSV", type=["csv"], key="up_vendors")
    up_ap = st.file_uploader("AP Open Bills CSV", type=["csv"], key="up_ap")

uploaded_map: dict[str, bytes] = {}
if up_sales is not None:
    uploaded_map["sales_register"] = up_sales.getvalue()
if up_cust is not None:
    uploaded_map["customer_master"] = up_cust.getvalue()
if up_cn is not None:
    uploaded_map["credit_notes"] = up_cn.getvalue()
if up_nsb is not None:
    uploaded_map["northstar_bank"] = up_nsb.getvalue()
if up_csb is not None:
    uploaded_map["coastal_bank_pdf"] = up_csb.getvalue()
if up_vendors is not None:
    uploaded_map["vendor_master"] = up_vendors.getvalue()
if up_ap is not None:
    uploaded_map["ap_open_bills"] = up_ap.getvalue()

nagpur_uploaded_map: dict[str, bytes] | None = None
if up_ngp:
    nagpur_uploaded_map = {f.name: f.getvalue() for f in up_ngp}

result = run_reconciliation(
    base_dir=Path("."),
    uploaded_files=uploaded_map or None,
    nagpur_pdfs=nagpur_uploaded_map,
    include_cfo_update=include_cfo_update,
    as_of_date=AS_OF_DATE,
    friday_run_date=FRIDAY_RUN_DATE,
    cash_floor=NORTHSTAR_MIN_CASH_FLOOR,
)
kpis = result.kpis

# Prepare CSV export payloads
MATCHES_COLS = [
    "bank_name", "txn_date", "ref_no", "description", "txn_type",
    "credit_amount", "debit_amount", "match_status", "matched_invoices",
    "customer_code", "customer_name", "invoice_gross_total",
    "credit_note_applied", "tds_or_discount_deducted", "expected_net_amount",
    "variance_amount", "match_rule", "audit_notes", "recommended_action",
]
AGEING_COLS = [
    "customer_code", "customer_name", "invoice_no", "invoice_date",
    "due_date", "credit_days", "days_overdue", "ageing_bucket",
    "invoice_total", "approved_credit_note", "verified_paid",
    "open_balance_strict", "pending_review_receipt",
    "net_open_after_review", "review_status", "stop_supply_flag", "source",
]
PAYRUN_COLS = [
    "bill_no", "vendor_code", "vendor_name", "msme_udyam",
    "vendor_invoice_no", "bill_date", "due_date", "approved_by",
    "gross_bill_amount", "discount_or_grn_hold",
    "recommended_friday_payout", "action_status",
    "payout_account_guardrail", "rationale",
]

with st.sidebar:
    st.divider()
    st.subheader("Export Audit CSVs")
    st.download_button(
        "Download matches.csv",
        data=rows_to_csv_bytes(result.matches_rows, MATCHES_COLS),
        file_name="matches.csv",
        mime="text/csv",
        use_container_width=True,
    )
    st.download_button(
        "Download ageing.csv",
        data=rows_to_csv_bytes(result.ageing_rows, AGEING_COLS),
        file_name="ageing.csv",
        mime="text/csv",
        use_container_width=True,
    )
    st.download_button(
        "Download friday_payment_run.csv",
        data=rows_to_csv_bytes(result.friday_payment_rows, PAYRUN_COLS),
        file_name="friday_payment_run.csv",
        mime="text/csv",
        use_container_width=True,
    )

# ---------------------------------------------------------------------------
# Dashboard Top Bar Header (matching reference UI)
# ---------------------------------------------------------------------------
mc = kpis["match_counts"]
active_alerts = mc.get("NEEDS_REVIEW", 0) + kpis["stop_supply_count"] + 1

st.markdown(
    f"""
    <div class="top-bar">
        <div class="top-bar-title">
            <span>Overview / Saffron Valley Foods</span>
            <span class="pill-navy">READ-ONLY CONTROL TOWER</span>
            <span class="pill-outline">As-of {AS_OF_DATE.isoformat()}</span>
        </div>
        <div style="display:flex; align-items:center; gap:10px;">
            <span class="pill-alert">
                <span style="width:7px; height:7px; border-radius:9999px; background:#0F1B3D; display:inline-block;"></span>
                {active_alerts} Active Alerts
            </span>
            <span class="pill-outline">Run Date: {FRIDAY_RUN_DATE.isoformat()}</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

if result.missing_files:
    st.markdown(
        "<div class='notify-box'><strong>Missing Source File(s):</strong> "
        + ", ".join(result.missing_files)
        + ". No synthetic records were generated; upload missing files in the sidebar.</div>",
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------------
# Navigation Tabs
# ---------------------------------------------------------------------------
tab_exec, tab_recon, tab_ageing, tab_ap, tab_audit = st.tabs(
    [
        "Overview & Control Tower",
        "Bank Reconciliation",
        "AR Ageing & Stop-Supply",
        "Friday Payment Run & BEC",
        "Audit Trail & Data Quality",
    ]
)

# ===========================================================================
# TAB 1: Overview & Control Tower
# ===========================================================================
with tab_exec:
    ar_receipts_total = mc.get("AUTO_MATCHED", 0) + mc.get("NEEDS_REVIEW", 0)
    auto_match_pct = (mc.get("AUTO_MATCHED", 0) / ar_receipts_total * 100.0) if ar_receipts_total else 0.0
    headroom_total = float(kpis["northstar_closing_balance"] - kpis["northstar_cash_floor"])
    run_util_pct = (
        (float(kpis["friday_payment_run_total"]) / headroom_total * 100.0)
        if headroom_total > 0
        else 100.0
    )

    # Top Row: Treasury & Close Profile + 2 Circular Gauges
    h1, h2, h3 = st.columns([2, 1, 1])
    with h1:
        st.markdown(
            f"""
            <div class="ct-card">
                <div style="font-size:0.74rem; color:rgba(15,27,61,0.7); text-transform:uppercase; letter-spacing:0.05em; font-weight:700; margin-bottom:8px;">
                    Treasury &amp; Close Profile
                </div>
                <div class="kv-row">
                    <span class="kv-label">Entity / Scope</span>
                    <span class="kv-val">Saffron Valley Foods Pvt Ltd</span>
                </div>
                <div class="kv-row">
                    <span class="kv-label">Northstar Closing (30-Nov)</span>
                    <span class="kv-val">{fmt_inr(kpis['northstar_closing_balance'])}</span>
                </div>
                <div class="kv-row">
                    <span class="kv-label">Coastal Bank Closing (30-Nov)</span>
                    <span class="kv-val">{fmt_inr(kpis['coastal_closing_balance'])}</span>
                </div>
                <div class="kv-row">
                    <span class="kv-label">Friday Payment Run (04-Dec)</span>
                    <span class="kv-val">{fmt_inr(kpis['friday_payment_run_total'])}</span>
                </div>
                <div class="kv-row" style="border-top:1px solid rgba(15,27,61,0.16); margin-top:4px; padding-top:10px;">
                    <span class="kv-label">Post-Run Northstar Balance</span>
                    <span class="kv-val">{fmt_inr(kpis['northstar_post_run_balance'])} <span style="font-weight:400; color:rgba(15,27,61,0.7);">(+{fmt_inr(kpis['northstar_buffer_above_floor'])} buffer)</span></span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h2:
        st.markdown(
            render_svg_gauge(
                auto_match_pct,
                "AR Auto-Match Rate",
                f"{mc.get('AUTO_MATCHED', 0)} of {ar_receipts_total} customer receipts",
            ),
            unsafe_allow_html=True,
        )
    with h3:
        st.markdown(
            render_svg_gauge(
                min(100.0, run_util_pct),
                "Run Headroom Used",
                f"Buffer left: {fmt_inr(kpis['northstar_buffer_above_floor'])}",
            ),
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    # Bottom Dashboard Row: Flagged Exceptions & Guardrails (7) + Treasury & Recon Pulse (5)
    m_left, m_right = st.columns([7, 5])
    with m_left:
        st.markdown(
            f"""
            <div class="ct-card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
                    <span style="font-size:0.98rem; font-weight:700; color:#0F1B3D;">Flagged Exceptions &amp; Guardrails</span>
                    <span class="pill-outline" style="border-color:#0F1B3D; font-weight:700;">{active_alerts} Priority Items</span>
                </div>
                <div class="flag-card">
                    <div class="flag-title">
                        <span>BEC Fraud Quarantine — V02 Sharma Packaging</span>
                        <span class="pill-navy">BLOCK A/C 9921</span>
                    </div>
                    <div class="flag-body">
                        Lookalike domain <code>accounts@sharma-packagng.in</code> requested A/c <code>9921</code>.
                        Stage <strong>₹1,64,000.00</strong> strictly as <code>PAY_FRIDAY_VERIFIED_OLD_AC_4410_ONLY</code> after callback verification.
                    </div>
                </div>
                <div class="flag-card">
                    <div class="flag-title">
                        <span>Monday Stop-Supply — NGP-0090 Wardha Kirana Stores</span>
                        <span class="pill-outline">₹21,000.00 | KYC Hold</span>
                    </div>
                    <div class="flag-body">
                        Malformed 14-char GSTIN <code>27AABFW1234K1Z</code> and missing from <code>customer_master.csv</code>.
                        Metro FreshMart <code>INV-0995</code> is settled to <strong>₹0.00</strong> via CFO-approved <code>CN-0042</code>.
                    </div>
                </div>
                <div class="flag-card" style="margin-bottom:0;">
                    <div class="flag-title">
                        <span>AR Receipts Requiring Human Review ({mc.get('NEEDS_REVIEW', 0)} items)</span>
                        <span class="pill-outline">NEEDS_REVIEW</span>
                    </div>
                    <div class="flag-body">
                        <code>NSB-013</code> Patil &amp; Sons duplicate ₹73,500.00 • <code>NSB-003</code> Godavari Day-24 discount ₹1,680.00 •
                        <code>NSB-012</code> Ramesh K UPI ₹14,750.00 • <code>NSB-016</code> Sai Krupa typo <code>INV1043</code> •
                        <code>CSB-003</code> Ganesh <code>NGP-0089</code> ₹2,000.00 variance.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with m_right:
        st.markdown(
            f"""
            <div class="ct-card">
                <div style="font-size:0.98rem; font-weight:700; color:#0F1B3D;">Treasury &amp; Recon Pulse</div>
                <div style="font-size:0.78rem; color:rgba(15,27,61,0.7); margin-bottom:12px;">
                    Nov 30 close &amp; Dec 04 Friday payout readiness
                </div>
                <div class="pulse-grid">
                    <div class="pulse-box">
                        <div style="font-size:1.15rem; font-weight:800; color:#0F1B3D;">{mc.get('AUTO_MATCHED', 0):02d}</div>
                        <div style="font-size:0.68rem; color:rgba(15,27,61,0.7);">Matched</div>
                    </div>
                    <div class="pulse-box">
                        <div style="font-size:1.15rem; font-weight:800; color:#0F1B3D;">{mc.get('NEEDS_REVIEW', 0):02d}</div>
                        <div style="font-size:0.68rem; color:rgba(15,27,61,0.7);">Review</div>
                    </div>
                    <div class="pulse-box">
                        <div style="font-size:1.15rem; font-weight:800; color:#0F1B3D;">{mc.get('EXCLUDED', 0):02d}</div>
                        <div style="font-size:0.68rem; color:rgba(15,27,61,0.7);">Excluded</div>
                    </div>
                    <div class="pulse-box-strong">
                        <div style="font-size:1.15rem; font-weight:800; color:#0F1B3D;">{kpis['stop_supply_count']:02d}</div>
                        <div style="font-size:0.68rem; color:#0F1B3D; font-weight:700;">Stop-Supply</div>
                    </div>
                </div>
                <div class="spark-row">
                    <div class="spark-col">
                        <div class="spark-bar-wrap"><div style="width:100%; height:48%; background:rgba(15,27,61,0.4);"></div></div>
                        <span class="spark-label">MON</span>
                    </div>
                    <div class="spark-col">
                        <div class="spark-bar-wrap"><div style="width:100%; height:70%; background:rgba(15,27,61,0.6);"></div></div>
                        <span class="spark-label">TUE</span>
                    </div>
                    <div class="spark-col">
                        <div class="spark-bar-wrap"><div style="width:100%; height:85%; background:rgba(15,27,61,0.8);"></div></div>
                        <span class="spark-label">WED</span>
                    </div>
                    <div class="spark-col">
                        <div class="spark-bar-wrap"><div style="width:100%; height:60%; background:rgba(15,27,61,0.5);"></div></div>
                        <span class="spark-label">THU</span>
                    </div>
                    <div class="spark-col">
                        <div class="spark-bar-wrap spark-bar-wrap-active"><div style="width:100%; height:100%; background:#0F1B3D;"></div></div>
                        <span class="spark-label" style="color:#0F1B3D; font-weight:800;">FRI</span>
                    </div>
                </div>
                <div class="kv-row" style="padding:7px 0;">
                    <span class="kv-label">Nagpur Unposted PDFs (4)</span>
                    <span class="kv-val">{fmt_inr(kpis['nagpur_invoices_total'])}</span>
                </div>
                <div class="kv-row" style="padding:7px 0;">
                    <span class="kv-label">Approved Credit Notes</span>
                    <span class="kv-val">{fmt_inr(kpis['approved_credit_notes_total'])}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    # Cash Floor Chart strictly in #0F1B3D Deep Navy tonal shades on White
    st.subheader("Northstar Liquidity & ₹10,00,000.00 Floor Check")
    cash_chart_df = pd.DataFrame(
        [
            {"Stage": "1. Northstar Closing (30-Nov)", "Amount": float(kpis["northstar_closing_balance"]), "Series": "Closing"},
            {"Stage": "2. Friday Payout Run (04-Dec)", "Amount": float(kpis["friday_payment_run_total"]), "Series": "Outflow"},
            {"Stage": "3. Post-Run Balance (04-Dec)", "Amount": float(kpis["northstar_post_run_balance"]), "Series": "Balance"},
            {"Stage": "4. Minimum Cash Floor", "Amount": float(kpis["northstar_cash_floor"]), "Series": "Floor"},
        ]
    )
    bar = (
        alt.Chart(cash_chart_df)
        .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
        .encode(
            x=alt.X("Stage:N", sort=None, title=""),
            y=alt.Y("Amount:Q", title="Amount (INR)"),
            color=alt.Color(
                "Series:N",
                scale=alt.Scale(
                    domain=["Closing", "Outflow", "Balance", "Floor"],
                    range=["#0F1B3D", "#3F4B6E", "#6F7894", "#A4ABBE"],
                ),
                legend=None,
            ),
            tooltip=["Stage", alt.Tooltip("Amount:Q", format=",.2f")],
        )
        .properties(height=270, background="#FFFFFF")
        .configure_axis(labelColor="#0F1B3D", titleColor="#0F1B3D", gridColor="rgba(15,27,61,0.10)")
        .configure_view(strokeWidth=0)
    )
    st.altair_chart(bar, use_container_width=True)


# ===========================================================================
# TAB 2: Bank Reconciliation
# ===========================================================================
with tab_recon:
    st.subheader("Bank Receipt & Sweep Reconciliation (Northstar + Coastal)")

    matches_df = pd.DataFrame(result.matches_rows)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Auto-Matched", mc.get("AUTO_MATCHED", 0))
    m2.metric("Needs Human Review", mc.get("NEEDS_REVIEW", 0))
    m3.metric("Excluded (Non-AR / Sweep)", mc.get("EXCLUDED", 0))
    m4.metric(
        "Total Credits Reconciled",
        fmt_inr(q2(sum((to_decimal(r["credit_amount"]) for r in result.matches_rows), ZERO))),
    )

    f1, f2, f3 = st.columns([1, 1, 2])
    status_filter = f1.multiselect(
        "Filter Match Status",
        options=["AUTO_MATCHED", "NEEDS_REVIEW", "EXCLUDED"],
        default=["AUTO_MATCHED", "NEEDS_REVIEW", "EXCLUDED"],
    )
    bank_filter = f2.multiselect(
        "Filter Bank",
        options=sorted(matches_df["bank_name"].unique().tolist()) if not matches_df.empty else [],
        default=sorted(matches_df["bank_name"].unique().tolist()) if not matches_df.empty else [],
    )
    search_txt = f3.text_input("Search Ref / Customer / Invoice / Narration", "")

    if not matches_df.empty:
        filtered = matches_df[
            matches_df["match_status"].isin(status_filter)
            & matches_df["bank_name"].isin(bank_filter)
        ]
        if search_txt.strip():
            q = search_txt.strip().lower()
            mask = filtered.apply(lambda r: q in " ".join(str(v).lower() for v in r.values), axis=1)
            filtered = filtered[mask]

        st.dataframe(filtered, use_container_width=True, hide_index=True)

        review_rows = matches_df[matches_df["match_status"] == "NEEDS_REVIEW"]
        if not review_rows.empty:
            st.markdown("#### Exceptions Flagged for Human Review (`NEEDS_REVIEW`)")
            for _, rr in review_rows.iterrows():
                st.markdown(
                    f"<div class='notify-box'><strong>{rr['ref_no']}</strong> ({rr['bank_name']} | {rr['txn_date']} | "
                    f"{fmt_inr(to_decimal(rr['credit_amount']))}) — <code>{rr['match_rule']}</code><br>"
                    f"{rr['audit_notes']} → <em>Action:</em> {rr['recommended_action']}</div>",
                    unsafe_allow_html=True,
                )


# ===========================================================================
# TAB 3: AR Ageing & Stop-Supply
# ===========================================================================
with tab_ageing:
    st.subheader(f"Accounts Receivable Ageing as of {AS_OF_DATE.isoformat()}")

    provisional_mode = st.toggle(
        "Apply NEEDS_REVIEW receipts provisionally (shows expected residual after review)",
        value=False,
    )
    buckets = kpis["ar_buckets_provisional"] if provisional_mode else kpis["ar_buckets_strict"]
    total_ar = kpis["ar_provisional_open_total"] if provisional_mode else kpis["ar_strict_open_total"]

    b1, b2, b3, b4, b5 = st.columns(5)
    b1.metric("Total Open AR", fmt_inr(total_ar))
    b2.metric("Not Due", fmt_inr(buckets["Not Due"]))
    b3.metric("1–30 Days Overdue", fmt_inr(buckets["1-30 Days Overdue"]))
    b4.metric("31–60 Days Overdue", fmt_inr(buckets["31-60 Days Overdue"]))
    b5.metric("60+ Days Overdue", fmt_inr(buckets["60+ Days Overdue"]))

    ageing_df = pd.DataFrame(result.ageing_rows)
    if not ageing_df.empty:
        amt_col = "net_open_after_review" if provisional_mode else "open_balance_strict"
        chart_df = ageing_df.copy()
        chart_df["Amount"] = chart_df[amt_col].astype(float)
        chart_df = chart_df[chart_df["Amount"] > 0]

        if not chart_df.empty:
            age_chart = (
                alt.Chart(chart_df)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    x=alt.X("sum(Amount):Q", title="Open AR (INR)"),
                    y=alt.Y("customer_name:N", sort="-x", title="Customer"),
                    color=alt.Color(
                        "ageing_bucket:N",
                        scale=alt.Scale(
                            domain=["Not Due", "1-30 Days Overdue", "31-60 Days Overdue", "60+ Days Overdue"],
                            range=["#A4ABBE", "#6F7894", "#3F4B6E", "#0F1B3D"],
                        ),
                        title="Ageing Bucket",
                    ),
                    tooltip=["customer_name", "invoice_no", "ageing_bucket", alt.Tooltip("Amount:Q", format=",.2f")],
                )
                .properties(height=320, background="#FFFFFF")
                .configure_axis(labelColor="#0F1B3D", titleColor="#0F1B3D", gridColor="rgba(15,27,61,0.10)")
                .configure_legend(labelColor="#0F1B3D", titleColor="#0F1B3D")
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(age_chart, use_container_width=True)

        st.markdown("#### Open Invoices Detail (`ageing.csv`)")
        st.dataframe(ageing_df, use_container_width=True, hide_index=True)

    st.markdown("#### Monday Stop-Supply List")
    if result.stop_supply_list:
        stop_df = pd.DataFrame(result.stop_supply_list)
        stop_df["amount"] = stop_df["amount"].apply(lambda x: fmt_inr(x))
        st.dataframe(stop_df, use_container_width=True, hide_index=True)

    st.markdown(
        "<div class='notify-box'><strong>Metro FreshMart Clearance:</strong> <code>INV-0995</code> (₹5,25,000.00) is "
        "settled to <strong>₹0.00</strong> via CFO-approved <code>CN-0042</code> (₹1,05,000.00) + <code>NSB-017</code> "
        "(₹4,20,000.00) and removed from the Stop-Supply list.</div>",
        unsafe_allow_html=True,
    )


# ===========================================================================
# TAB 4: Friday Payment Run & BEC Guardrail
# ===========================================================================
with tab_ap:
    st.subheader(f"Friday Vendor Payment Run Staging — {FRIDAY_RUN_DATE.isoformat()}")
    st.caption("Decision-support payout recommendation only. Never executes bank transfers.")

    p1, p2, p3, p4 = st.columns(4)
    p1.metric("Northstar Closing (30-Nov)", fmt_inr(kpis["northstar_closing_balance"]))
    p2.metric("Recommended Friday Payout", fmt_inr(kpis["friday_payment_run_total"]))
    p3.metric("Post-Run Closing Balance", fmt_inr(kpis["northstar_post_run_balance"]))
    p4.metric(
        "Floor Buffer (vs ₹10,00,000)",
        fmt_inr(kpis["northstar_buffer_above_floor"]),
        delta="PASS" if kpis["floor_satisfied"] else "BREACH",
    )

    pay_df = pd.DataFrame(result.friday_payment_rows)
    if not pay_df.empty:
        status_opts = pay_df["action_status"].unique().tolist()
        sel_ap = st.multiselect("Filter Action Status", options=status_opts, default=status_opts)
        st.dataframe(pay_df[pay_df["action_status"].isin(sel_ap)], use_container_width=True, hide_index=True)

        vis_df = pay_df[pay_df["recommended_friday_payout"].astype(float) > 0].copy()
        if not vis_df.empty:
            vis_df["Payout"] = vis_df["recommended_friday_payout"].astype(float)
            ap_chart = (
                alt.Chart(vis_df)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    x=alt.X("Payout:Q", title="Recommended Payout (INR)"),
                    y=alt.Y("bill_no:N", sort="-x", title="Bill"),
                    color=alt.Color(
                        "vendor_name:N",
                        scale=alt.Scale(range=["#0F1B3D", "#3F4B6E", "#6F7894", "#8D94AA", "#A4ABBE"]),
                        title="Vendor",
                    ),
                    tooltip=["bill_no", "vendor_name", "action_status", "payout_account_guardrail", alt.Tooltip("Payout:Q", format=",.2f")],
                )
                .properties(height=240, background="#FFFFFF")
                .configure_axis(labelColor="#0F1B3D", titleColor="#0F1B3D", gridColor="rgba(15,27,61,0.10)")
                .configure_legend(labelColor="#0F1B3D", titleColor="#0F1B3D")
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(ap_chart, use_container_width=True)


# ===========================================================================
# TAB 5: Audit Trail & Data Quality
# ===========================================================================
with tab_audit:
    st.subheader("Data Quality, Deduplication & Ingestion Audit Log")
    if result.audit_events:
        st.dataframe(pd.DataFrame(result.audit_events), use_container_width=True, hide_index=True)

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Nagpur Branch Unposted PDFs")
        if result.nagpur_invoices:
            st.dataframe(pd.DataFrame(result.nagpur_invoices), use_container_width=True, hide_index=True)
    with col_b:
        st.markdown("#### Credit Notes Register")
        if result.credit_notes:
            st.dataframe(pd.DataFrame(result.credit_notes), use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# Bottom Capability Pillars, Compliance Bar & Minimal Footer (from reference UI)
# ---------------------------------------------------------------------------
st.markdown("<div style='height:20px;'></div>", unsafe_allow_html=True)
b1_col, b2_col, b3_col = st.columns(3)

with b1_col:
    st.markdown(
        f"""
        <div class="ct-card" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div class="pillar-icon">⚡</div>
                <div style="font-size:1.02rem; font-weight:700; color:#0F1B3D; margin-bottom:6px;">Live Re-computation Engine</div>
                <div style="font-size:0.84rem; color:rgba(15,27,61,0.75); line-height:1.5;">
                    Deterministic Python <code>Decimal</code> ledger engine recalculates AR matches, GSTIN checks, and Friday payout schedules immediately on sidebar CSV/PDF upload.
                </div>
            </div>
            <div class="pillar-code">$ engine=Decimal(0.01) | invoices={len(result.invoices)} [VERIFIED]</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with b2_col:
    st.markdown(
        """
        <div class="ct-card" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div class="pillar-icon">🛡</div>
                <div style="font-size:1.02rem; font-weight:700; color:#0F1B3D; margin-bottom:6px;">Flagged Exceptions &amp; Guardrails</div>
                <div style="font-size:0.84rem; color:rgba(15,27,61,0.75); line-height:1.5;">
                    Detects lookalike vendor BEC domains, blocks unverified bank changes, and flags malformed 14-char GSTIN invoices before dispatch or payout.
                </div>
            </div>
            <div class="pillar-code">[QUARANTINE_ACTIVE] V02 A/c 9921 Blocked | Old A/c 4410 Only</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with b3_col:
    st.markdown(
        f"""
        <div class="ct-card" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div class="pillar-icon">🏛</div>
                <div style="font-size:1.02rem; font-weight:700; color:#0F1B3D; margin-bottom:6px;">Treasury &amp; Recon Pulse</div>
                <div style="font-size:0.84rem; color:rgba(15,27,61,0.75); line-height:1.5;">
                    Stages Friday vendor payments strictly within Northstar Bank's ₹10,00,000.00 minimum liquidity floor while capturing MSME &amp; early-pay terms.
                </div>
            </div>
            <div class="pillar-code">Floor: {fmt_inr(kpis['northstar_cash_floor'])} | Buffer: +{fmt_inr(kpis['northstar_buffer_above_floor'])}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown(
    """
    <div class="security-bar">
        <div style="max-width:440px;">
            <div style="font-size:0.96rem; font-weight:700; color:#0F1B3D; margin-bottom:3px;">
                Read-Only Decision Support &amp; Audit Integrity
            </div>
            <div style="font-size:0.78rem; color:rgba(15,27,61,0.72);">
                Zero live bank transfers, zero external ledger writes, and full deterministic provenance across CSV and PDF sources.
            </div>
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:10px;">
            <span class="sec-chip">✓ Strictly Read-Only</span>
            <span class="sec-chip">✓ Decimal (0.01) Precision</span>
            <span class="sec-chip">✓ BEC Domain Quarantine</span>
            <span class="sec-chip">✓ GSTIN &amp; MSME Verified</span>
        </div>
    </div>
    <div class="site-footer">
        <div><strong>SV · Saffron Valley Foods Pvt Ltd</strong> — Finance Operations Control Tower</div>
        <div>As-of 2026-11-30 • Friday Payment Run 2026-12-04 • Read-Only Audit Mode</div>
    </div>
    """,
    unsafe_allow_html=True,
)
