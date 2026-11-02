# Step 8 — SRM / Procurement

Step 8 is implemented in the shared FastAPI service, Next.js browser workspace and Expo Android/iOS application. Internal staff open **Procurement** at http://localhost:4000/procurement. Linked suppliers sign in through the existing login and are routed to **Supplier portal** at http://localhost:4000/supplier. API remains on **9001**; the browser remains on **4000**. No application sample suppliers, stock, invoices or payment records were created.

## Shared records and authority

Procurement reuses the existing Product, Supplier, UOM, Payment Terms, Warehouse and Bin masters. The `procurement_requirements` introduced in Step 7 remain the canonical requirement records; their quantities are never copied into a second independent demand database. `procurement_documents` and `procurement_lines` carry requisitions, RFQs, supplier quotations, award decisions, POs, ASNs, supplier invoices and verified payment vouchers. Typed command schemas and server transitions enforce the rules for each document kind.

Every write is serialized under the same company lock used by stock, credit and master changes. Stable command UUIDs and request fingerprints protect retries; versions reject stale approvals/edits. `procurement_events` records actors, decisions, snapshots, revisions and receipt provenance, with database triggers preventing UPDATE/DELETE. All amounts use Decimal arithmetic and company currency rounding. Procurement history fixes product base UOM, referenced UOM precision, company currency and money precision so settings cannot reinterpret past commitments.

Form command IDs are retained while the workspace remains open. Retry an interrupted request using the unchanged form. After closing/restarting an uncertain operation, inspect existing documents and audit history before entering it again. Procurement and stock changes are online workflows, not an offline queue.

## 8.1–8.2 Requirements and requisitions

- **Manual purchase requirement** selects a canonical product, receiving warehouse, required date and quantity in **base UOM**.
- Stock shortages and reorder detection continue to refresh Step 7's generated requirements. The Procurement view shows gross requirement, quantity already committed, and **Remaining to source**.
- Requisition lines reference those requirement IDs and reserve sourcing quantities immediately, including while a requisition is still a draft. A second requisition cannot claim the same uncovered quantity. Cancelling a draft or rejecting the requisition releases its claim.
- A requisition has one receiving warehouse, a required date and one line per product. Submit it for a different authorized user's approval before creating RFQs.
- Requirement commitment follows the sourcing chain and incoming goods. Unreceived PO quantities, uninspected/held receipts and accepted goods waiting for putaway cover existing demand. Damaged and rejected quantities do not cover replacement needs. Putaway reduces outstanding manual demand; generated requirements use the current stock projection. Gross warehouse reorder signals and net purchasing demand therefore need not display the same quantity.

## 8.3–8.6 RFQs, supplier selection and distribution

Create an RFQ from an approved requisition, choose active **approved** suppliers, enter closing date and commercial terms, and publish it. The RFQ freezes requested SKUs, quantities, UOM/conversion factors, receiving warehouse and ship-to information. Complete the warehouse's actual address in Master Data for production use.

By default RFQs use the product purchase UOM. Base demand must convert exactly to that UOM's precision. Disable **Use purchase UOM** when requesting prices in base units instead. Requested quantities cannot be silently rounded up.

**Publish to supplier inboxes** creates durable, supplier-specific portal invitations in the business transaction. This is real in-app distribution. It does **not** send email/SMS or claim external delivery. A supplier can view only RFQs it was invited to, even when it knows another document ID. Supplier onboarding/public registration is implemented in [Step 9](STEP-9-SUPPLIER-ONBOARDING.md). Procurement continues to use the canonical approved Supplier Master and administrator-provisioned logins; enrolled supplier validity is checked before new RFQs and POs.

To provision access:

1. Create a real user with the built-in **Supplier** role in Administration → Users.
2. In Procurement → **Link supplier login**, map that user to the existing Supplier Master.
3. Supplier identity is immutable for that login. Use a separate login for a different supplier. Access can be revoked, and user/session deactivation is also enforced.

Owners/admins receive access-management authority without acquiring supplier identity themselves. Blocked/inactive suppliers can see their linked history while new commercial submissions are blocked; revoked mappings cannot access the portal.

## 8.7–8.10 Supplier offers, comparison and award

An invited supplier can open an RFQ and **Submit / revise my quotation** online. Buyers may also record an actual supplier offer on its behalf; the capture source and actor are recorded. Supplier offers include reference, validity, delivery date, lead time, MOQ, payment terms, unit prices, discounts, tax rates, freight, other charges and tax on those charges. Every RFQ line must be quoted once using its frozen UOM and quantity.

One current quotation exists per supplier/RFQ. Revisions before closing preserve previous snapshots in the audit history. Submitted offers cannot change after an award recommendation locks sourcing. Use the existing quotation's revision control rather than creating a duplicate offer.

**Compare supplier offers** compares the same RFQ basket across suppliers, including price, delivery suitability, lead time, terms and **landed total**. Landed total includes quoted goods tax, freight, other charges and charges tax. It is not an assumption about recoverable tax or inventory accounting valuation. Base-unit landed cost is provided only for single-product offers; unlike units across mixed SKUs are not averaged into a misleading unit price.

Recommend an offer with a reason, then obtain another authorized person's approval. The system does not automatically award the cheapest bid or accept a late offer. The selected supplier must still be approved and its offer current. Other suppliers cannot see competitors' quotations, comparisons, internal recommendation notes or approval history.

## 8.11–8.15 PO, acknowledgement, ASN and inbound tracking

Create a PO from an approved award. It copies the approved commercial lines, supplier legal details, terms, warehouse and delivery commitment. Submit the draft and obtain independent PO approval before it is visible as an approved order to the supplier.

The supplier accepts/rejects the PO online and confirms a promised delivery date. Buyers can record an actual supplier confirmation with supporting evidence in the action note; its staff capture source remains explicit. Acknowledgement does not change the approved price or quantities. Supplier performance keeps the original approved delivery commitment as its benchmark.

An acknowledged PO supports one or more **Dispatch advice / ASN** records with quantities, actual dispatch date, ETA, carrier and tracking reference. Outstanding advice and already-received quantities are deducted before allowing another ASN, preventing duplicate advised quantities. Suppliers/buyers can update recorded location and ETA. Tracking reflects authenticated advice and recorded updates, not a fabricated live carrier feed.

The browser and native app show inbound advice/status alongside the same POs. Warehouse users have nonfinancial PO/ASN/line lookups in WMS; they do not gain access to bid prices, supplier invoices or payment administration.

## 8.16 GRN, QC and putaway integration

Warehouse receiving now supports **Purchase order**, **ASN**, and **Purchase order line** selectors in the existing GRN form. Receiving still uses product **base quantities**, even when the PO uses cartons or another purchase UOM.

- Supplier, PO code, product, line and receiving warehouse must match the approved acknowledged PO. The cumulative physical receipt cannot exceed its ordered base quantity.
- For a selected ASN, Expected equals the remaining advised base quantity; Received records the actual arrival and its shortage. Damaged is part of received physical stock, not accepted stock.
- Unadvised receiving cannot consume quantities already covered by an open ASN without selecting that advice.
- GRNs post through the existing WMS ledger and create `procurement_receipt_lines`. A receipt is linked once to its PO line/ASN and the actual stock operation.
- For PO-linked goods, select **Receipt line** during QC and putaway. Accepted/rejected/hold results are attributed to that receipt. Aggregate QC or putaway cannot consume a linked PO lot without provenance.
- Held/damaged/rejected stock dispositions and approved write-offs also require the receipt reference when consuming linked quarantine. Disposal is preserved in audit evidence and does not erase historical supplier rejection/damage metrics. Ordinary damage after putaway remains an inventory event rather than rewriting original supplier acceptance.

Step 7's external-reference GRNs remain supported for legacy/unlinked receipts. An external reference matching a known internal PO is rejected as a bypass. Legacy external receipts are not silently relabelled as accepted PO receipts and cannot qualify a new three-way match without a separately verified migration/reconciliation process.

## 8.17–8.18 Supplier invoice and three-way match

Suppliers may submit invoices online; finance can register/correct them internally. Each invoice has a supplier invoice number, PO, invoice date, declared total, lines, freight/other charges and taxes. The server calculates its total and due date from the approved terms. Supplier/number uniqueness prevents duplicate registration, including changes in case. Received, held or rejected unapproved invoices can be revised with the current version while preserving their original identity and previous snapshots.

**Run three-way match** checks:

1. The PO is approved and currency agrees.
2. Invoice quantities fit the PO and actual **QC-accepted** GRNs, after deducting quantities already claimed by other matched/pending/approved/paid invoices.
3. UOM/conversion factor, unit price, discount and tax match the approved PO exactly.
4. Declared total equals the calculated total at company currency precision.
5. Freight and other charges do not exceed the remaining approved charge budgets, and charges tax agrees.

Tolerance is zero. Uninspected, held, damaged and rejected goods cannot enable payment. Differences produce **Held** with explicit reasons; there is no automatic variance override. A matched invoice can be submitted for approval by a different authorized person, with a fresh matching check. Supplier-visible hold reasons are sanitized; internal audit and other invoice claim details remain private.

## Verified invoice → payment chain

An approved matched invoice exposes its unpaid balance. Finance can **Record verified settlement** with amount, actual payment date, method, evidence reference and note. A different authorized reviewer verifies it before the payment record is **Posted**. Pending as well as posted settlements reserve invoice balance; duplicate evidence references and overpayment are blocked. Partial settlement produces Part Paid; full settlement produces Paid. Suppliers see posted payments and their own invoice status, not unverified pending vouchers.

This completes the procurement **record and approval chain** through payment. It records evidenced external settlements; it does **not** execute a bank transfer, initiate a payment gateway transaction, calculate withholding, convert currencies or post general-ledger journals. Step 11 Finance can consume these canonical invoices/payment vouchers for accounting rather than creating another supplier invoice database. Record only real payments with evidence; do not mark a planned transfer as completed.

## 8.19 Supplier performance

The internal dashboard and supplier's own portal report actual PO/receipt/invoice history: completed orders, on-time delivery against approved commitment, overdue open POs, QC receipt-line pass rate, receipt lines with damage/rejection, unresolved quality lines, invoiced price variance, approved invoice value and posted payments. Empty evidence returns **Not measured**, not an invented 100% score. Quality percentages count receipt lines; unlike base quantities such as kilograms and individual pieces are not summed into a single unit-weighted quality percentage.

## Role and approval boundaries

| Role | Scope |
| --- | --- |
| Buyer | Requirements, requisitions, RFQs, recorded offers, recommendations, draft POs and inbound execution |
| Procurement Manager | Buyer workflows plus independent requisition/award/PO approval and commitment withdrawal |
| Supplier | Linked account's invited RFQs, offers, approved POs, acknowledgement, ASN, invoices, posted payments and performance |
| Warehouse | Existing WMS stock/QC controls and nonfinancial purchasing lookups |
| Finance | Procurement visibility, supplier invoice registration/matching/approval, evidenced payment recording/approval |
| Auditor | Company procurement read-only |
| Owner / System Administrator | All internal controls and supplier-access administration, with the same prohibition on self-approval |

Requisition, award, PO, invoice and payment approval all require a different maker/reviewer. A real second authorized user is needed; no extra application login or default password was seeded. Approved documents with receipt/invoice/payment history cannot be erased through cancellation. Returns, debit notes, payment reversals, PO amendments, partial-short-close exceptions and GL corrections need their dedicated later workflows; this module does not fabricate compensating receipts or reverse real bank activity.

## Verification and device acceptance

Automated scenarios cover the multi-role chain, denied supplier access, quotation immutability, duplicate sourcing, UOM conversion, PO/ASN receipt bounds, receipt-linked quality/disposal, held invoices, invoice correction, legacy stock command retry compatibility and independent payments. Real PostgreSQL concurrency tests race invoice matching against the same accepted GRN and payment recording against the same invoice balance. Immutable evidence is retained only under disabled companies/users in the dedicated `_test` database.

`scripts/check-procurement-local.py` performs read-only business checks against this project's ports 9001/4000, with normal login/logout and no credential output. Physical Android/iOS acceptance, signing and store distribution remain separate from JavaScript/Hermes export checks. See `MOBILE-DEVICE-CHECKS.md` and the root README for final validation counts.

Final validation: **134 backend tests**, **26 shared/client tests** and **47 browser workflows** pass, including the complete multi-role procurement chain. Web/mobile TypeScript and lint, the optimized Next.js production build, Android/iOS JavaScript/Hermes exports, Alembic drift check and Python dependency checks pass. Live procurement API/browser checks pass on **9001/4000**. Existing passwords were preserved; no production business transactions or external messages/payments were created.


Step 11 integration: once company Finance is activated, source transactions feed
the shared accounting ledger. Sales credit checks use live ledger balances; issued
customer invoices, statements, COD receipts and canonical procurement payments are
connected to their operational records. The earlier verified-position and handoff
boundaries above describe behavior before activation. See [Finance](STEP-11-FINANCE.md)
for opening-balance controls and the current accounting workflow.
