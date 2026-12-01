# Financial & Control Decisions — November 2026 Close

**Entity:** Saffron Valley Foods Pvt Ltd  
**As-of Date:** `2026-11-30` | **Friday Payment Run:** `2026-12-04` | **Northstar Cash Floor:** `₹10,00,000.00`

---

## 1. What Changed After CFO Meera Iyer's 16:45 Email Update

The 16:45 email from CFO Meera Iyer introduced four material updates that changed AR settlement, cash balances, vendor prioritization, and the Friday payment run:

| Area | Before 16:45 Email | After 16:45 Email | Financial / Operational Impact |
|---|---|---|---|
| **Credit Note `CN-0042` (`INV-0995`)** | Blank `Approved By` in `credit_notes.csv`; ₹1,05,000.00 unapproved; `INV-0995` showed ₹1,05,000.00 residual dispute and kept Metro FreshMart at Stop-Supply risk | Explicitly approved by Meera Iyer | Total approved CNs increased from `₹14,350.00` to **`₹1,19,350.00`**; Metro FreshMart `INV-0995` (₹5,25,000.00 - ₹1,05,000.00 CN - ₹4,20,000.00 `NSB-017`) is **`₹0.00`** and **removed from Stop-Supply list** |
| **Northstar Nov 28–30 Addendum** | Statement ended Nov 27 (`₹21,99,350.55`); Vidarbha `INV-0988` unpaid; `B-512` looked open | 4 transactions appended (`NSB-019` +₹39,900, `NSB-D028` -₹2,00,000 sweep, `NSB-D029` -₹1,90,000 `KAO/541`, `NSB-020` +₹11,500 `BAL INV1023`) | Northstar Nov 30 closing balance is **`₹18,60,750.55`**; `INV-0988` settled; `B-512` (`₹1,90,000.00`) excluded as already paid; `INV-1023` balance reduced by ₹11,500.00 |
| **Udyam MSME Classification** | `V01` Nashik Spice Mills & `V02` Sharma Packaging listed as `Unknown` | Both `V01` and `V02` confirmed as **Udyam MSMEs** (alongside `V06` Micro MSME) | Protects statutory 45-day MSME payment compliance & prevents Monday raw material / packaging supply halt |
| **`V02` Sharma Packaging `B-506` (₹1,64,000.00)** | Held/blocked pending bank verification | **Included** in Friday payment run (`₹1,64,000.00`) to avoid Monday stop-supply, **strictly quarantined to verified old A/c `4410`** | Friday run increased from `₹6,64,700.00` to **`₹8,28,700.00`**; post-run Northstar balance = **`₹10,32,050.55`**, leaving **`₹32,050.55`** buffer above the `₹10,00,000.00` floor |

---

## 2. BEC Fraud Guardrail (`V02` Sharma Packaging)

- **Anomaly Detected:** `vendor_master.csv` shows `V02` bank account changed on `2026-11-24` to A/c ending **`9921`** via `accounts@sharma-packagng.in` (typosquatted lookalike domain missing the `'i'` in `sharmapackaging.in`).
- **Control Decision:**
  - Strictly **BLOCK** any payout to A/c `9921` on both `B-506` (`₹1,64,000.00`) and future bill `B-514` (`₹98,000.00`, due `2026-12-21`).
  - Stage `B-506` as `PAY_FRIDAY_VERIFIED_OLD_AC_4410_ONLY` — disburse strictly to verified old A/c **`4410`** only after out-of-band phone callback verification using trusted vendor master records.

---

## 3. AR Ingestion, Deduplication & KYC Controls

1. **Nagpur Unposted PDFs (`₹1,55,580.00`):**
   - `NGP-0087` (`₹46,200.00`), `NGP-0089` (`₹57,020.00`), and `NGP-0090` (`₹21,000.00`) parsed directly via `pypdf`.
   - `NGP-0089` exhibits a **₹2,000.00 casting discrepancy** on the PDF (`Taxable ₹52,400 + CGST ₹1,310 + SGST ₹1,310 = ₹55,020.00`, whereas printed Invoice Total is `₹57,020.00`), explaining Ganesh Wholesale's `CSB-003` remittance of `₹55,020.00` (flagged `NEEDS_REVIEW`).
   - `NGP-0091_scan.pdf` is a scanned image PDF; parsed with OCR attempt + deterministic verified fallback (`Patil & Sons`, `27AAEFP6619M1ZR`, `₹31,360.00`).
2. **Deduplications:**
   - `INV-1027` (`Nandi Foods Distribution`, `₹63,000.00`) appeared twice in `sales_register_tally_export.csv` and was deduplicated to 1 entry.
   - `C13` (*Sri Balaji Traders Pvt Ltd*, 45 days) shared GSTIN `27AAJFS2231K1Z3` and contact `Mahesh Joshi` with `C01` (*Shree Balaji Traders*, 30 days). Merged into `C01` retaining 30-day terms.
   - `B-509` (`Deccan Logistics`, `DL/1187`, `₹42,500.00`) excluded as a duplicate of `B-508`.
3. **Monday Stop-Supply Flag (`NGP-0090`):**
   - *Wardha Kirana Stores* (`NGP-0090`, `₹21,000.00`) has a malformed 14-character GSTIN (`27AABFW1234K1Z`, missing 15th check digit) and is absent from `customer_master.csv`. Flagged `STOP_SUPPLY_MONDAY` until KYC/GSTIN is verified.

---

## 4. Bank Reconciliation & Exception Policy (`matches.csv`)

- **Excluded (`5` items):** `NSB-006` (FD interest ₹18,432.00), `NSB-018` (CBIC GST refund ₹23,640.00), `NSB-D028` / `CSB-005` (₹2,00,000.00 internal bank sweep), and `NSB-005` (bounced cheque `004512`, reversed via `NSB-D008` and later repaid via `NSB-019`).
- **Auto-Matched (`17` items):** Includes exact matches, group-company payer (`NSB-010` Kaveri Holdings LLP -> Kaveri Mart LLP), multi-invoice bundle (`NSB-008` `INV-1007 + INV-1008 + INV-1033 = ₹1,40,000.00`), TDS u/s 194Q (`NSB-009` ₹250.00, `CSB-006` ₹180.00), valid Day-7 2% early-pay discount (`NSB-014` `INV-1038` ₹43,218.00), CN-adjusted settlements (`NSB-011`, `NSB-017`), and explicit balance (`NSB-020` `INV-1023` ₹11,500.00).
- **Flagged `NEEDS_REVIEW` (`5` items):**
  - `NSB-003` (`INV-1018` short-paid ₹1,680.00 — 2% discount taken on Day 24 after 10-day window expired).
  - `NSB-012` (UPI ₹14,750.00 from contact `Ramesh K` -> partial payment toward `INV-1023`).
  - `NSB-013` (Duplicate receipt ₹73,500.00 from `Patil & Sons` for already-settled `INV-1012` — confirm refund or offset against open `INV-1030` ₹28,350.00).
  - `NSB-016` (Sai Krupa Ent ₹36,750.00 — narration cites `INV1043` belonging to Nandi Foods; matches Sai Krupa's open `INV-1034`).
  - `CSB-003` (Ganesh Wholesale ₹55,020.00 vs `NGP-0089` ₹57,020.00 — ₹2,000.00 casting discrepancy on branch PDF).

---

## 5. Friday Payment Run Staging (`2026-12-04`)

| Bill | Vendor | Payout | Decision |
|---|---|---:|---|
| `B-506` | Sharma Packaging (`V02`, MSME) | ₹1,64,000.00 | `PAY_FRIDAY_VERIFIED_OLD_AC_4410_ONLY` (Block A/c `9921`) |
| `B-508` | Deccan Logistics (`V03`) | ₹42,500.00 | `PAY_FRIDAY` (overdue Nov 28) |
| `B-511` | Nashik Spice Mills (`V01`, MSME) | ₹3,18,000.00 | `PAY_FRIDAY` (MSME due Dec 2) |
| `B-513` | Rathi Chillies (`V06`, Micro MSME) | ₹69,000.00 | `PAY_FRIDAY_PARTIAL_GRN` (46/50 bags per `GRN 5120`; hold ₹6,000.00) |
| `B-515` | Kisan Agro Oils (`V04`) | ₹2,35,200.00 | `PAY_FRIDAY_EARLY_DISCOUNT` (2% / ₹4,800.00 discount before Dec 5) |
| `B-503`, `B-512` | `V01`, `V04` | ₹0.00 | `EXCLUDE_ALREADY_PAID` (`NSB-D014`, `NSB-D029`) |
| `B-509` | Deccan Logistics (`V03`) | ₹0.00 | `EXCLUDE_DUPLICATE_BILL` (`DL/1187`) |
| `B-510` | Bharat Cartons (`V05`) | ₹0.00 | `HOLD_UNAPPROVED` (blank `Approved By`) |
| `B-514` | Sharma Packaging (`V02`, MSME) | ₹0.00 | `SCHEDULE_LATER` (due `2026-12-21`; preserves ₹10L floor) |
| **Total** | | **₹8,28,700.00** | **Post-run Northstar Balance: ₹10,32,050.55 (+₹32,050.55 buffer)** |
