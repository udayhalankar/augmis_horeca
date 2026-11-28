# Extended scope ES-001–005

This batch implements catalogue classification, controlled replenishment and ad hoc purchasing over the existing shared services. SRM & Sourcing and Purchasing/P2P are peers under Supply Chain, following the later ES-015/016 refinement. Finance continues to own settlement; no duplicate transaction database is introduced.

## Navigation and shared forms

Sales/O2C groups CRM, Pricing, Sales Orders and Customer Commerce. Supply Chain groups SRM & Sourcing, Purchasing/P2P, Warehouse and Logistics. Browser and native navigation use shared business-group metadata and existing permission checks. Supplier/customer portal accounts retain their restricted entry points.

Purchasing opens requirements/requisitions/POs and downstream purchasing records. SRM opens supplier sourcing/RFQs/offers/awards; links preserve the same document chain. Table-specific creation actions use the existing compact shared modal, searchable references, validation and attachment service.

## Configure catalogue and stock replenishment

1. In **Master Data → Product families**, optionally create a family; give each variant its own canonical Product/SKU, variant description, UOM, cost and tax classification.
2. In **Products**, distinguish stock goods, non-stock goods and services; catalogue membership/approval; procurement eligibility; sales eligibility; and public publication. Publicly sold stock must be active, approved, in the catalogue and eligible for sales. Enabling procurement does not publish it.
3. In **Warehouses**, explicitly enable replenishment at sites that should inherit Product defaults. This prevents unintended orders at every existing warehouse.
4. In **Products**, enable automatic replenishment and configure reorder level, safety stock, target stock, buyer, lead time, purchase pack and minimum purchase. Reorder must cover safety stock, and target must exceed both. Target/reorder are base units; purchase pack/minimum use purchase UOM and its conversion factor.
5. Optionally create a **Replenishment policy** for a product/site. An active override replaces the complete Product policy for that pair; its own enable flag is explicit site consent.
6. Ensure the common approval matrix has an independent eligible approver. Preferred supplier is optional for competitive sourcing; if required/configured, the supplier must be eligible.
7. Open **Supply Chain → Purchasing/P2P → Replenishment** to evaluate and inspect calculations, coverage and linked documents.

Usable available stock is after reservations and excludes unavailable stock. The trigger is inclusive (`available <= reorder`). Unreserved firm demand and active PR/PO/receipt coverage are counted once. Quantity is rounded upward to compatible purchase/base precision, packs and minimum purchase. The canonical system requirement remains linked to the generated PR.

Generation submits for independent approval; it never approves, distributes an RFQ or releases a PO. Incomplete buyer/cost/approval/supplier configuration produces a visible draft exception. Submitting that draft revalidates the controls. A rejected automatic PR holds generation under the same policy revision until reviewed. Delayed supply remains coverage with an action; surplus requires an audited buyer decision rather than silent changes to issued commitments.

Stock/demand/policy changes and the existing Work scheduler run evaluations. `WORK_SCHEDULER_ENABLED` controls scheduled catch-up. A company lock, command receipts and persisted coverage prevent duplicate concurrent/retried requests. Explicit catch-up remains available when scheduling is disabled.

## Service coverage

Create an approved canonical **service** Product and a **Service coverage policy** for its site. Configure expiry, remaining entitlement or calendar schedule, quantity, lead time, buyer, contract reference, budget, purpose and acceptance scope; explicitly enable renewal. Service periods create ordinary PRs and follow independent approval, RFQ, PO, invoice matching and Finance payment. Existing unfulfilled coverage blocks duplicate renewal; accepted periods do not regenerate. Entitlement resets only after recorded entitlement rises above its threshold. Updating contract coverage/entitlement remains an evidenced business action; no usage meter is invented.

Service acceptance is recorded against an approved PO by an authorized person other than its maker. It supports partial acceptance, prevents overacceptance and substitutes for GRN in three-way matching. Services never create on-hand balances, ASNs or stock ledger entries.

When Finance is active, approved non-stock/service invoices post their net lines to **Non-stock goods and services expense**, retain HSN/SAC and acceptance evidence, and use the existing input-tax, AP and payment postings. They do not invent inventory or GRNI balances. Stock invoice valuation and existing settlement controls remain unchanged.

## Manual and catalogue exceptions

**Manual purchase requirement** is the primary non-catalogue request. Enter description, type, category, UOM/quantity, estimated cost, GST/HSN or SAC, purpose, department, budget, site, date and service scope where applicable. Similar catalogue matches are suggested; an explicit reason is required to continue despite a match. Attachments link to the request and PR through Document Management.

Non-catalogue stock goods must be mapped to an approved canonical SKU before a PR can proceed. One-off non-stock goods/services use approved specifications through the standard PR/RFQ/PO/invoice/payment chain without dummy inventory SKUs. Supplier-visible lines exclude internal budget and estimated cost metadata. Auction sourcing still requires canonical Product IDs; null ad hoc lines are refused explicitly.

**Catalogue item exception** retains justified emergency/project/disabled-automation requests. A reason and independent purpose reference prevent duplicate open demand; enabled automatic coverage is checked. Existing history and audit links are preserved.

## Migration and acceptance

Migrations: `20261127_es01_05` → `20261127_repl_sites` → `20261127_service_coverage`. Existing Products backfill as approved catalogue stock with procurement/sales eligibility retained; existing publication flags are preserved. Automatic replenishment and site enablement default off. No production policies, contracts or assignments are fabricated.

The pre-change main backup and isolated restore evidence are in `artifacts/es01-05-pre-migration-*`; encrypted backups are under `var/backups`. Technical results and browser screenshots use `artifacts/es01-05-*`. New backend scenarios are in `services/api/tests/test_extended_foundation.py`; browser scenarios are in `tests/e2e/extended-foundation.spec.ts`.

User UAT should verify one enabled stock/site at its exact reorder boundary, retry without a duplicate PR, independent approval and normal PO/receipt flow; an incomplete-policy draft; an ad hoc service through independent acceptance and matching; and portal isolation. Laptop and physical Android acceptance require the user's execution and are not inferred from builds or browser viewport checks.

Map selection, dashboard/storage-map expansion, backorder/hide policies and other ES-006+ or later product-field deltas remain separate scope. Deployment and go-live remain on hold.

## Technical evidence

- Full backend regression: **371 passed** (`es01-05-api-final.log`). Subsequent changes passed focused Finance/reporting/procurement checks (**63**), policy/master/concurrency checks (**37**), catch-up/WMS/concurrency checks (**34**), and the final service accounting/SAC chain (**2**). These subsets overlap; they are not an additive total.
- Browser regression: **29 existing scenarios passed**. The two new scenarios initially exposed missing proxy routes and excessive evaluation of unconfigured sites. After fixes, **both new scenarios passed** (`es01-05-browser-final.log`), covering the compact service request, attachments/budget, inclusive pack-rounded PR generation, retry without duplicates and coverage drill-through.
- Shared/API-client tests: **43 passed**; frontend component tests: **5 passed**. Workspace typecheck, lint, production web build and Android export passed. Browser/mobile-viewport screenshots were visually reviewed.
- Main migration completed at **20261127_service_coverage**. The post-migration encrypted backup passed isolated restore verification: **2 companies and 312 attachment checksums** (`es01-05-post-migration-restore.log`).
- Read-only main demo checks passed grouped navigation, new master access, frontend proxy access, shared 600px form and existing illustrated catalogue. API health passed on **9001**; web remains on **4000**. No test transactions or automatic policies were installed in the main company.
- ES-038 was appended to the scope register. The original 131,406-byte prefix was verified against its recorded SHA-256; earlier scope entries were not edited.

Business sign-off and physical Android acceptance remain pending the user's UAT. These technical checks do not constitute go-live approval or a production-scale capacity assessment.
