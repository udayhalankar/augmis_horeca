# Step 11 — Finance

Finance is available at **http://localhost:4000/finance** and in the native application's Finance module. All money-changing actions require a connection. Permissions separate viewing, setup, transaction entry, independent approval, tax verification and bank reconciliation. Owner, System Administrator and Finance receive the applicable permissions; auditors have read-only access. Approval always requires a different authorized user.

## First use and opening balances

1. Configure company details, GSTIN/state (when GST is enabled), currency, rounding precision, timezone and one open financial year containing today in Administration.
2. Before activating Finance, refresh existing verified customer credit positions, including historical order coverage. Reconcile delivered orders and existing supplier payments. Review pending COD collections and include already verified collections in opening books. An undelivered order must not already be included in historical invoiced coverage.
3. Open Finance and choose **Activate Finance**. Enter the evidence reference for verified opening books. This imports outstanding AR, approved supplier invoice balances, physical stock, received-not-invoiced PO goods and undelivered dispatched stock exactly once. Customer opening overdue/current portions are separate accounting documents. Aggregate opening snapshots cannot reconstruct original invoice aging: the overdue portion is dated one day past due and the current portion is due on activation day; accurate historical invoice buckets require an invoice-level migration. Historical GST is not re-claimed by importing opening AP.
4. Add actual cash/bank accounts. A nonzero opening balance creates a pending opening transaction; a different Finance user must approve it against evidence. No bank balances or transactions are invented. Cash cannot be negative; bank outflows respect the configured overdraft.

Activation is company-specific and has not been performed automatically for the real company. It locks manual sales credit-position snapshots and fixes currency, money precision and accounting timezone. Legacy companies remain on the earlier verified-position workflow until activation. Historic imports are represented as opening balances, not newly issued tax invoices.

## Automatic accounting sources

| Operational fact | Finance effect |
| --- | --- |
| Physical WMS stock movement | Inventory/GRNI or variance posting by immutable inventory-ledger ID, at standard cost captured when the movement posts |
| Sales dispatch | Warehouse inventory becomes goods in transit; no second stock ledger |
| Positive verified POD, including partial delivery | Customer invoice for actual delivered quantities, AR/sales/output GST, and transit-to-COGS posting |
| Evidenced delivered pickup after WMS dispatch | Same customer invoice and COGS flow, sourced from the canonical Sales Order |
| Undelivered stock received back into WMS | Stock returns from goods in transit at original dispatch cost |
| Approved matched procurement invoice | AP, received-not-invoiced clearing, price variance/freight and input GST awaiting verification |
| Approved existing procurement payment voucher | Same canonical voucher feeds AP/cash accounting; Finance does not create another procurement settlement |
| Independently verified logistics COD | Receipt in settlement clearing and automatic allocation to the corresponding issued POD invoice |
| Approved transporter freight bill | Freight and pending tax against settlement clearing, with the original logistics bill retained as source |

Postings run inside the same company-locked database transaction as the source command. Source keys and command receipts prevent duplicate journals, documents, settlements and retry submissions. Synchronization can reconcile missing source postings without recreating operational documents. Reservations do not change physical stock value. Internal stock moves net to zero. Delivery charges appear once; the final partial invoice takes rounding residuals. Missing destination/HSN/issuer tax details keep a customer invoice in **Source exceptions** until tax verification. Complete missing product HSN/SAC and verify the pending invoice; COD allocation is retried automatically when the invoice becomes issuable.

## Receivables and credit control

Customer invoices appear automatically. Do not manually re-enter a delivery as a Finance invoice. **Customer receipts**, **Credit notes** and **Refunds** have their own table and create action, with entry forms in the common modal. Receipts/refunds require completed settlement references, then independent approval. Open a posted receipt or credit note and choose **Allocate receipt / credit** to select invoices and amounts. Allocations are immutable and cannot exceed unapplied credit or invoice balance, cross customers/companies or cross currencies.

Credit notes retain original invoice references and line quantities/tax snapshots; pending and posted notes count against the original line limit. They do not move stock. Refunds consume available unallocated customer credit and the selected cash/bank balance. Stock returns remain WMS operations.

**Credit control** updates the existing Customer Master's credit limit and active/blocked status. Sales checks live ledger outstanding and overdue invoices plus confirmed, unbilled order exposure; invoice recognition removes that amount from order exposure exactly once. Existing approval fingerprints expire when relevant facts change. **Aging** supports an as-of date with current, 1–30, 31–60, 61–90 and 90+ day buckets. Unallocated credits remain visible separately, so aging gross open invoices can differ from net AR.

**Party statements** show opening balance, dated debit/credit activity and running/closing balance. Download customer/supplier statements, aging and GST CSVs. Customer commerce accounts now show ledger balances, issued documents and receivables statement downloads; customer identity is server-bound. Supplier statement access is likewise bound to the linked supplier account.

## Payables

Supplier invoices retain the procurement three-way match. Finance's **Supplier invoices** tab also shows imported opening payables. **Payment vouchers** are the existing procurement documents. Choose the funding bank in Finance, record the actual completed settlement evidence, and obtain independent approval. Payments created in Procurement without a bank assignment post through settlement clearing; use **Cash & bank → Assign verified settlement** to map that already posted amount once.

Supplier **Debit notes** record agreed supplier credits/disputes against a specific invoice, taxable value and tax separately. They require independent approval and reduce the canonical invoice's remaining payable. Pending notes and vouchers reserve the same remaining balance, preventing overpayment. Approved source invoices cannot be cancelled through Procurement; use finance adjustments with evidence.

## Cash, bank and reconciliation

Create bank/cash accounts and record transfers between them with independent approval. Settlement assignment reclassifies an existing COD/payment clearing entry; it does not create another receipt or payment. The approval inbox includes openings, transfers and assignments.

Import a complete bank statement with opening/closing balances and dated transaction lines. Positive values mean money into the bank; negative values mean outflows. Every nonzero line needs a unique bank transaction reference; opening plus transactions must equal closing. Periods cannot overlap and later statements must continue consecutively from the preceding closed statement and its balance. Empty statements are supported.

Open a reconciliation and match each bank line to one or more book entries from the same bank. Signed totals must match exactly and a book entry can be matched once. An open match can be undone with audit evidence. Record a bank charge or interest directly from an unmatched bank line; independent approval posts and matches it automatically. Closing requires another authorized user, all bank lines matched, and **book closing = bank closing + outstanding book movements**. Closed periods reject backdated bank postings and match edits. This application records completed bank transactions; it does not execute transfers with a bank.

## GST and audit

Sales/purchase registers retain issued invoices and their credit/debit adjustments. Output GST, pending input GST, eligible input GST and non-recoverable tax are distinct accounts. A tax reviewer records the verified place of supply and input eligibility before pending purchase tax is reclassified. Register columns distinguish CGST/SGST, IGST and unclassified amounts. Input eligibility is an evidenced Finance decision, not an automatic claim based solely on purchasing an item.

Issued invoice snapshots include source Sales Order/POD, issuer/customer particulars, HSN/SAC, UOM, quantities, taxable values, rates, tax split and payment terms. Printable HTML downloads can be printed/saved as PDF by the browser. Invoice/credit-note numbering accepts letters, digits, hyphen and slash and is limited to 16 characters. Configure the company and product tax details before fulfilment. Accountant review is still required for legal invoice timing, signatures, reverse-charge/export/cess/e-invoice applicability and statutory filing; GSTR filing, IRN generation and bank execution are not implemented in this milestone. Invoice fields follow the [CBIC invoice particulars reference](https://cbic-gst.gov.in/gst-invoice-rules.html); it is not a certification of statutory compliance.

The journal uses balanced debit/credit legs and a database deferred balance constraint. Journals, entries, allocations, events, statement lines, funding links and tax assessments cannot be updated/deleted. Posted document facts are immutable; allocation versions can advance. Closed financial years reject new postings and a year containing entries cannot move its boundaries. Company scope and party/bank identity are checked on every command and report.

## Working capital and validation

Dashboard: net AR, AP, warehouse stock, goods in transit, cash/bank, settlement clearing, overdue AR, due AP, aging and working capital. The journal view includes a trial balance and difference. Inventory uses standard cost captured at physical posting, not FIFO/weighted-average valuation; subsequent master cost changes affect future movements. Existing opening cost bases are frozen for pre-activation sources.

Automated verification results are recorded in README after checks complete. Physical-phone touch, long forms, role access and interrupted-network acceptance remain separate from JavaScript exports; see MOBILE-DEVICE-CHECKS.md. No demonstration finance rows, bank balances or opening accounting activation are inserted into the real company as part of automated tests.


Verified on 2026-10-31:

- Full API regression: 164 passed; final Finance suite: 16 passed, including six subsequently added credit/period/scope/statement cases. See `artifacts/step11-api-all.log` and `artifacts/step11-finance-final.log`.
- Shared/client: 35 passed (`artifacts/step11-shared-final.log`).
- Browser: 55 of 56 passed in the full run; the access-denied wording failure was corrected and all seven foundation scenarios then passed. The Finance scenario covers activation, source invoicing, receipt maker/checker, allocation, printable invoice, bank match and responsive shared components. See `artifacts/step11-browser-all.log` and `artifacts/step11-foundation-browser-verified.log`.
- Final web production build: passed (`artifacts/step11-web-final.log`).
- Web/mobile lint and TypeScript: passed. Alembic reports no new upgrade operations; the Finance migration is applied to the local application database.
- Android/iOS Hermes exports: `artifacts/step11-mobile-final/`.
- Local API 9001 and browser 4000 respond; existing owner authentication and Finance status/catalog work. Real-company Finance activation remains false.
- Screenshots: `artifacts/step11-finance-desktop.png`, `artifacts/step11-finance-mobile-width.png`.

Physical-phone acceptance and signed installable builds remain pending. Opening balances, tax configuration and real bank evidence must come from verified company books.
