# Step 5 — Quotation & Sales Order Management

**Step 7 update:** Warehouse now owns allocation, picking, packing and dispatch with actual inventory ledger postings. The earlier manual stock handoff endpoints reject these transitions. Customer delivery evidence remains in Sales. See [Inventory & WMS](STEP-7-INVENTORY-WMS.md), including treatment of historical orders without WMS reservations. The rest of this document records the Step 5 scope and its original inventory boundary.

Open **Sales Orders** → **Sales desk**, or `http://localhost:4000/sales`.
The shared FastAPI service stays on **9001**. The Expo app opens the same business
workflows from Sales Orders. Original concept/milestone/HTML assets are unchanged.

## Delivered scope

| Requirement | Implementation |
| --- | --- |
| Quotation | Canonical customer/product/UOM, item quantities, live shared pricing, discounts, GST, delivery address/date/charge/tax, payment terms, validity, notes and printable browser document. |
| Approval | Shared margin/discount/threshold rules and payment-term exceptions; submission, approval/rejection by another authorized manager, reason and audit events. Changed live prices/rules require a new revision or draft recalculation. |
| Revisions | One quotation number with immutable numbered versions and their line snapshots; browser/native revision history. New revision resets approval. |
| Conversion | Current approved, unexpired quotation converts atomically into one **confirmed** Sales Order. Exact request retries return the original receipt; another conversion is rejected. |
| Direct orders | Manual, CRM and e-commerce channel inputs create the same canonical Sales Order/line records and use the Step 3 pricing service. Channel access and assigned customer scope are checked on the server. |
| Credit | Credit limit, verified outstanding/overdue, other confirmed order exposure and current unaccounted exposure; missing/stale balances hold credit. Separate finance exception with reason, expiry and exposure fingerprint. |
| Lifecycle | Draft → Confirmed → Credit Approved → Allocated → Picking → Packed → Dispatched → Delivered → Closed; controlled cancellation before dispatch. Accepted order quantities/prices are immutable. |
| Repeat ordering | Reorder drafts priced at current rules; per-customer/product consumption cycles, last accepted order, expected reorder/reminder dates, assigned CRM repeat-order calls and fulfillment of prior reminders. |
| Field capture | Browser/native new-order drafts can queue locally. Synchronization creates a server draft with current prices, never confirms it. Pending/needs-review states remain visible. |

Customer-linked CRM opportunities have **Prepare quotation** and **Prepare CRM
order** links. Prospect opportunities must first be linked to their canonical
customer. Orders reference existing masters; they do not duplicate Product,
Customer or Supplier records.

## First use

1. Confirm the customer's assigned sales executive, active payment terms, price
   list, billing/delivery address and credit limit in shared masters. Products
   require active UOMs and usable prices for their selected channel. Pickup can
   use an account without a delivery address.
2. Open Sales desk, prepare a quotation and save to review server prices. Use
   **Create new revision** with a revision note when changing an offer. Submit;
   ordinary offers approve automatically, exceptions need another sales manager.
3. Convert the current approved quotation, or prepare a direct Sales Order and
   confirm it after any required commercial review. Confirmation establishes
   central demand even when credit is held.
4. Finance opens **Credit positions** and verifies a dated balance with a source
   reference. Check/release credit on the order, or ask another finance approver
   to review its exact exposure. Customer blocking cannot be overridden.
5. An operations-authorized user records each completed external fulfilment
   handoff, including evidence reference, every line's full ordered quantity and
   explicit physical-action attestation. Finance reconciles the accounted order
   amount before an authorized user closes a delivered order.
6. Configure consumption cycles under **Repeat orders**, or let the service infer
   a cycle from at least two distinct historical accepted-order dates. Due
   reminders create the executive's real CRM repeat-order-call tasks.

Finance balance/coverage administration and adding new repeat profiles are in
the browser. Native users can review balances, approve credit where authorized,
configure existing cycles and perform field quotation/order workflows.

## Credit accounting boundary

Step 5 uses **finance-verified positions**, not a general ledger. Each customer
position records currency, as-of date, outstanding, overdue, verifier, source
reference and audit history. Positions older than one company-local day are
stale. Overdue balances hold credit even when total exposure fits the limit.

Exposure = verified outstanding + unaccounted non-cancelled confirmed orders +
this order's unaccounted amount. Held orders also count conservatively. Finance
can mark amounts already included in receivables or settled using order coverage;
this prevents counting them again as unbilled demand. Coverage cannot exceed the
order total, move backwards, cover another customer/currency or precede the
order's confirmation. Omitting an existing coverage row does not remove it.
A delivered order cannot close until its full amount is accounted for. Closing
never silently removes unbilled credit exposure.

Exceptions last eight hours and are bound to the customer version, verified
position version, all confirmed-order exposure and company-local date. Allocation
and dispatch recheck live credit. A changed exposure/date invalidates a prior
exception. Delivery records physical truth after dispatch. Later invoicing,
receipts, allocations and reversals must replace/extend this explicit bridge
without counting the same receivable and unbilled order twice.

## Fulfilment boundary

The Step 5 lifecycle records **evidenced full-order manual handoffs**. It does
not reserve stock, create pick tasks, move inventory, post dispatch stock,
record a signed POD or post an invoice/receipt. Those integrations belong to
Warehouse, Logistics and Finance milestones. Arbitrary stage jumps and partial
line evidence are rejected. Allocated/picking/packed cancellation requires
warehouse authority and a real release reference; dispatched orders need a
future returns workflow. Orders already accounted by finance require reversal
before cancellation.

`GET /api/v1/sales/demand/{id}` gives authorized downstream roles canonical line
IDs, product/UOM IDs, ordered/base quantities and delivery details, without
costs/prices or customer credit balances. Integrations must use the shared
transition service and its live credit gate when allocating/dispatching.

## Offline and repeat behavior

New direct-order drafts persist by company/user in browser localStorage or
native SQLite. Existing document editing, approvals and confirmation require
connectivity. Lookup selections require the workspace to have loaded online;
offline browser cold starts and offline photo uploads are not implemented.
Drafts remain on the original device/account after signout. Sign back into the
same account to synchronize or discard them. A lost acknowledgement retries the
same command ID; server receipts prevent duplicates. Validation/permission
conflicts remain for review. Discard only removes the device copy, so check
server orders before replacing an uncertain/rejected draft.

Repeat forecasts use credit-released orders and their confirmation dates. With
no explicit cycle, the median positive gap between up to six distinct recent
order dates estimates consumption (bounded 1–365 days). Same-day orders do not
invent a cycle. Reminder lead time is capped at the cycle. The scheduler checks
every five minutes while the API runs and supports multiple workers through
company transaction locks and unique reminder/task relationships. Configure
`REPEAT_SCHEDULER_ENABLED` / `REPEAT_SCHEDULER_INTERVAL_SECONDS` locally. Test
servers disable it. Reminders are in-app CRM tasks; email/SMS/push is not sent.

## Persistence and authorization

Migration `165c1c6ac402` adds quotations, immutable revisions/lines, orders/lines,
document events, credit positions/coverage, repeat profiles/reminders and command
receipts. Applied to the existing local PostgreSQL database; role seeding
preserves existing credentials. No demo products/customers/orders were inserted
into the application database.

Every mutation locks the company transaction boundary used by master/pricing
writes, checks optimistic document versions and persists an actor-scoped command
receipt. Database uniqueness, foreign keys and quantity/status constraints back
up application validation. User inputs cannot set accepted totals or approvals.

Sales executives see their own documents and assigned customers. Managers have
company-wide sales oversight and commercial review. Finance has credit position,
exception and closure controls. Operations records fulfilment. Warehouse and
logistics roles can read the nonfinancial demand projection. Owner/system admin
have all controls, including the same prohibition on self-approval. The existing
customer-commerce role is not granted internal order creation; customer identity
mapping and storefront checkout belong to the commerce milestone.

## Verification

Regression validation: 97 API tests, 18 shared/client tests and 32 browser E2E tests, web/mobile lint and TypeScript, optimized web production build, Android/iOS Hermes exports, Alembic model consistency and Python dependency checks. Live sales API and browser proxy checks pass on 9001/4000. Backend
cases cover pricing authority, revisions, approval separation, conversion,
credit exposure/coverage, stale positions, lifecycle evidence, offline command
replay and repeat CRM tasks. Browser cases exercise the corresponding user flows
and a narrow viewport. `scripts/check-sales-local.py` checks the running API and
browser proxy read-only, with login/logout as its only writes.

Physical Android/iOS acceptance and signed app distribution remain pending; use
`docs/MOBILE-DEVICE-CHECKS.md`. Existing dependency audit findings remain tracked
in `docs/DEPENDENCY-NOTES.md`.



Step 11 integration: once company Finance is activated, source transactions feed
the shared accounting ledger. Sales credit checks use live ledger balances; issued
customer invoices, statements, COD receipts and canonical procurement payments are
connected to their operational records. The earlier verified-position and handoff
boundaries above describe behavior before activation. See [Finance](STEP-11-FINANCE.md)
for opening-balance controls and the current accounting workflow.
