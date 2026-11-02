# Step 10 — Logistics

Open **Logistics** in the browser sidebar (`http://localhost:4000/logistics`).
The Expo app has a driver workspace; Driver-role users open it automatically.
Internal planners use the browser workspace for delivery/run creation, assignments,
reordering, exception handling, returns and finance review. Lists use shared tabs,
table headers and record dialogs, with the relevant create action above each table.

## Before the first route

1. In Master Data create the warehouse dispatch and returns/hold bins. Create an
   active vehicle with a positive load capacity, registration and optional 3PL.
2. Create an active Driver-role login in Administration. Link it to exactly one
   active Driver Master; record the driving licence number and expiry. Connect
   the vehicle/driver to the same transporter when using a 3PL.
3. Confirm and credit-release the normal Sales Order, then reserve, pick and pack
   through WMS. A delivery order needs an address and verified coordinates for
   that address; coordinates from CRM can supply the billing-address location.
4. In Logistics → Deliveries, create a delivery from that packed SO. Specify the
   planned date, location/radius and agreed COD due (no more than the SO total).
5. In Delivery runs, create a named route for the same date and dispatch warehouse,
   select the driver/vehicle/transporter and select its deliveries. Open the run
   to move stops up/down. Sequence is manual; customer navigation opens Google
   Maps. Road-distance optimization, traffic services and background tracking
   are not part of this milestone.

## Execute a route

The driver sees assigned runs, ordered stops, addresses/contact details, items,
COD and navigation links. Start the run on its scheduled day with a fresh GPS fix.
Assignments, active masters, licence dates, credit and load capacity are rechecked.
A driver/vehicle cannot have two unfinished runs on the same date. Starting calls
existing WMS dispatch for each packed SO: stock leaves the dispatch bin once.
A retry/redelivery of already dispatched stock never dispatches it again.

At the stop, capture GPS and check in. Position accuracy must be 100 m or better,
timestamp within five minutes (up to 30 seconds clock skew), and distance within
the delivery radius (default 200 m, configurable 20–1000 m). A manager can correct
coordinates with a reason before check-in or after a recorded exception. Previous
coordinates and fixes remain in history. Device/browser GPS is client-reported;
this is proximity validation, not hardware attestation or continuous tracking.
Browser geolocation requires localhost or HTTPS; a phone using a LAN HTTP URL
should use the Expo app or an HTTPS browser deployment.

Record POD using actual delivered **base UOM** quantities, receiver, fresh GPS and
photo or signature. Browser supports camera/file photo and drawn signature;
native supports camera photo. Partial/failed delivery needs a reason; failed means
zero delivered quantities and no COD. A successful POD must account for every
original unit cumulatively before the SO becomes Delivered. The immutable attempt
contains receiver, timestamp, location, lines and private encrypted evidence.

Record actual cash/UPI/bank COD with a receipt/transaction reference. An independent
finance user verifies it in COD collections. COD records do not silently reduce
credit exposure or post bank/general-ledger entries. Uncollected COD stays visible.

For an exception, finish the current run, then reschedule remaining goods on a
new run, or receive them into a returns/hold bin in the dispatch warehouse. Return
receipt posts an auditable inventory ledger entry into **hold**, never directly
available stock; existing QC/putaway controls release it. Returned goods cannot
also be redelivered. A partly delivered order with the balance returned stays a
partial exception for later returns/credit-note handling. Unstarted runs/plans
can be cancelled with a reason; cancellation frees their assignments.

## Freight, KPIs and Finance handoff

Register one aggregate transporter invoice (freight and tax) against a completed
3PL run. A different finance user approves/rejects it; original amounts and source
references cannot be rewritten. Corrections to rejected finance facts require a
later evidenced adjustment workflow, rather than editing historical facts.

KPIs use an explicit date range and company timezone:

- OTIF: fully delivered by original promised date / due, non-cancelled deliveries.
  Rescheduling preserves the original promise and does not reset lateness.
- Fill rate: average fulfilled fraction per order line, avoiding addition of
  incompatible units across products.
- Cost/delivery: approved transporter freight including tax / successful stop
  attempts on those billed runs. Own-fleet expense allocation awaits Finance.

Successful delivery publishes an immutable `delivery.completed` event containing
SO ID, POD ID, invoice eligibility and collection due. COD and freight publish
related handoff events. CRM, internal sales and the customer storefront use the
same SO; storefront delivery status reflects logistics exceptions too. Step 11
can consume these stable events to create invoices/receipts idempotently. No
customer invoice, bank transaction or GL entry is fabricated by Step 10.

## Authority and verification

All writes are company-scoped, permission checked, serialized by the company lock,
versioned and command-idempotent. Drivers can read/execute their assigned routes;
warehouse staff receive returns, and Finance independently reviews money records.
POD, evidence and logistics events are protected against update/delete in PostgreSQL;
COD/freight provenance and amounts are immutable. Attachments are authenticated,
encrypted and limited to PNG/JPEG up to 5 MB. POD is online-only. After an uncertain
request, retry unchanged data or refresh the route to inspect its recorded state.

Automated checks and actual-device acceptance results are recorded separately in
README and `MOBILE-DEVICE-CHECKS.md`. No demonstration orders, fleet or customers
are created in the application database by this milestone.


Verified on 2026-10-31: 153 API integration tests, 31 shared/client tests and all
53 browser E2E tests passed. Browser checks include the packed-order → run → GPS
→ uploaded POD → same SO Delivered flow and restricted driver navigation. Web/mobile
lint and TypeScript, the web production build, Android/iOS Hermes exports, local
9001/4000 authenticated catalog checks, and Alembic model consistency passed.
Physical-phone GPS/camera/navigation acceptance and signed native builds remain
pending; JavaScript exports are not signed installable applications.


Step 11 integration: once company Finance is activated, source transactions feed
the shared accounting ledger. Sales credit checks use live ledger balances; issued
customer invoices, statements, COD receipts and canonical procurement payments are
connected to their operational records. The earlier verified-position and handoff
boundaries above describe behavior before activation. See [Finance](STEP-11-FINANCE.md)
for opening-balance controls and the current accounting workflow.
