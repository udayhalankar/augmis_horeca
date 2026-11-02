# Step 7 — Inventory & Operations / WMS

**Step 8 update:** WMS now supports approved internal POs and ASNs, receipt-specific QC/putaway, linked quarantine disposal, and supplier invoice matching. See [SRM / Procurement](STEP-8-SRM-PROCUREMENT.md). Existing external-reference receipts remain auditable legacy records.

The shared FastAPI inventory service is implemented for the browser and Expo mobile application. Open **Warehouse** at http://localhost:4000/wms, or the Warehouse module in the mobile application. Existing Sales Orders and canonical Product, Supplier, Warehouse and Bin masters are reused. No sample stock or commercial records were inserted into the application database.

## Stock authority and audit

- `inventory_ledger` is append-only, with database triggers rejecting UPDATE and DELETE. Entries record the operation/document reference, actor, timestamp, product, immutable base UOM, warehouse, bin, quantity in/out, reservation delta and resulting balance. Corrections create new entries.
- `inventory_balances` is the transactional projection, with database constraints preventing negative quantities, negative reservations, reservations above stock, and reservations outside the sellable bucket. Every stock-changing command writes its ledger legs and balance changes in the same transaction. Company row locks serialize stock operations with master changes, credit releases and order changes.
- Commands carry stable UUIDs, versions where appropriate, company/user scope and payload fingerprints. A retry of an unchanged open form after a lost acknowledgement returns its original result; a changed payload with the same ID is rejected. Form command IDs are held in memory: after closing/restarting an uncertain action, inspect Operations/ledger before submitting a new command. No stock operation is queued offline.
- All quantities are in the product **base UOM**, including receiving, count, adjustment, reservation, transfer, picks and ledger. The saved Sales Order base quantity supplies demand. Base-UOM decimal precision is enforced. UOM and bin hierarchy changes cannot reinterpret stock history; stocked locations cannot be deactivated.
- The browser provides filters, paginated ledger/operation/order/requirement lists, bin balances and a printable pick list. Mobile provides the same commands with native forms and record cards.

## Balances and availability

On Hand includes goods physically in the warehouse: receiving, QC accepted, sellable, reserved, picked/staged, hold, damage and rejected stock. In-transit warehouse transfers are reported separately and excluded from warehouse On Hand. Reserved includes unpicked reservations and picked goods committed to orders. Available is unreserved sellable stock in active storage bins with active warehouse/zone/rack ancestry and an active product/base UOM. Receiving, accepted-before-putaway, hold, damage, rejected, picked and in-transit quantities are unavailable for new orders.

The public catalogue reads this same availability projection, converted down to the supported sales-UOM precision. Products without inventory records retain the honest “Availability to be confirmed” indicator. Checkout continues to create the standard Sales Order; WMS explicitly reserves credit-approved demand. A catalogue indicator does not guarantee reservation.

## Receive → QC → putaway

1. Configure active warehouse locations, including receiving, storage and dispatch staging bins, in Master Data. Use an active approved supplier.
2. **Receive / GRN** records the supplier PO reference, supplier delivery reference, expected and received quantities, and damaged quantities. It allocates the shared GRN sequence. Shortage is expected minus received. Undamaged receipts enter receiving quarantine; damaged receipts enter damage. Duplicate supplier/PO/delivery combinations are rejected even with a fresh command ID. Over-receipts are rejected.
3. **QC / resolve hold** splits inspected quantities into accepted, rejected or hold, with an inspection note. A later hold inspection can accept or reject held quantities. Inspection operates on fungible product/bin stock; lot/batch/expiry traceability is outside this milestone.
4. **Putaway accepted stock** moves QC-accepted goods into a storage bin in the same warehouse, where they become available. Both debit and credit legs are recorded. It can release accepted stock within the same storage bin after hold inspection.

Step 8 adds internal PO/ASN selection and cumulative receipt controls to these same GRNs. External-reference receipts still identify their provenance explicitly and cannot bypass a known internal PO. Accepted receipt quantities now feed three-way supplier invoice matching. Inventory accounting valuation and GL posting remain separate finance work.

## Sales demand → reserve → pick → pack → dispatch

1. Confirm/release credit through the shared Sales Order service. WMS shows credit-approved demand without commercial prices, costs, margins or credit balances.
2. **Reserve available stock** chooses a warehouse, rechecks live credit and allocates unreserved storage stock in creation order. A shortage can reserve the available portion, but the order remains Credit Approved until every line is fully reserved. Retry reservation after replenishment. Changing warehouse requires releasing the existing allocation first.
3. **Confirm selected picks** records the actual picker and timestamp for selected complete reservation lines, source bin and quantity. It moves goods into a selected dispatch staging bin in the same warehouse. Repeating an already-completed pick is rejected; unpicked reservations remain committed.
4. **Complete packing** requires all lines picked, then records cartons, weight, packing reference and Packed status.
5. **Dispatch packed order** rechecks current credit and exact picked quantities, deducts goods from dispatch staging, posts ledger entries and advances the same Sales Order to Dispatched atomically. Delivery evidence continues through Sales; route planning/POD is Step 10.
6. **Release / return all stock** removes reservations and returns picked goods to their original storage bins, with a reason. Perform the physical return before recording it. A confirmed-order cancellation invokes the same stock release inside the cancellation transaction; permissions and warehouse release evidence still apply. Dispatched goods require a later returns workflow.

The former Sales `handoff` API cannot allocate, pick, pack or dispatch: those transitions now require WMS. Existing historical order statuses are retained without inventing past stock movements. An old packed/allocated order without inventory reservations must be physically reconciled, released back to Credit Approved and fulfilled through WMS; a legacy dispatched order can still record actual delivery. Do not backfill unverified quantities.

## Transfers, counts and adjustments

- **Bin transfer** moves unreserved sellable goods between storage bins in the same warehouse. Reservations and quarantine cannot be moved through this shortcut.
- **Dispatch warehouse transfer** debits sellable source stock and records a separate in-transit bucket. The selected destination must be a different warehouse. **Receive warehouse transfer** then debits in transit and credits the destination storage bin exactly once. This milestone receives a transfer in full; split receipts or transfer loss require a dedicated later exception workflow, not an invented receipt.
- **Hold / damaged stock** segregates unreserved goods with a recorded reason. Held quantities require QC before becoming available again. Rejected/damaged quantities remain physically on hand and unavailable until a documented approved adjustment or later supplier-return workflow removes them.
- **Start cycle count** records a product/bin/state, expected quantity, reserved quantity and balance version. The requesting counter submits the physical count. A matched count closes without a stock movement; a variance becomes Pending Approval. Any stock movement or reservation change invalidates a stale count. Start a fresh count rather than overwriting the new stock position.
- **Request stock adjustment / opening stock** records a signed quantity change and reason, without altering stock. A different authorized reviewer approves or rejects it. Approval rechecks the captured stock version and nonnegative/unreserved constraints, then posts the adjustment and ledger atomically. Self-approval is forbidden, including for owners. Opening inventory must use this process or an actual supplier receipt; never edit stock balances directly.

## Reorder and procurement requirements

Stock operations and product/warehouse master changes refresh persisted `procurement_requirements`. **Refresh reorder detection** also evaluates all company warehouses explicitly. When Available is below Reorder Level, replenishment targets the higher of Reorder Level and Safety Stock. Unreserved order demand is netted against currently free stock, then combined with the reorder signal using the larger deficit, yielding **one net requirement per product/warehouse**, rather than summing overlapping shortages twice. Base-UOM precision rounds procurement needs upward. Satisfied requirements resolve; repeated refreshes update the same row.

These are shared procurement demand records for Step 8, not Purchase Orders. PO commitment, supplier selection, lead times, incoming purchase supply and purchasing approval are not claimed here.

## Access

Owner and System Administrator have all WMS actions; Operations has WMS operations and independent variance review. Warehouse staff can receive, inspect, move, transfer, reserve, pick, pack, count and request adjustments, but cannot approve their own/others' variances or dispatch customer orders. Logistics Manager can dispatch packed orders and handle warehouse transfers. Auditor is read-only. Sales executives and customer logins cannot call warehouse endpoints. Browser proxy and native bearer calls enforce the same server permissions and tenant scope.

For an opening adjustment, create a real second user with Operations or another authorized reviewer role through Administration. No extra seeded login or default password was created.

## Validation

Tests cover receipt shortage/damage/QC/hold, immutable ledger evidence, transfers, reservation/shortage/reorder netting, picking/staging, packing/dispatch, cancellation, independent/stale/negative adjustments, cycle-count snapshots, base-UOM precision, master guards, tenant scope and permissions. A real two-session PostgreSQL concurrency test races two orders for the last unit. Immutable evidence from this test is retained under a disabled company/user only in the dedicated `_test` database, rather than weakening ledger protection for cleanup.

Browser tests exercise the full receiving-to-dispatch flow, catalogue availability, retry after a lost GRN acknowledgement, independent opening-stock approval and a narrow screen. See the root README for final check counts and `MOBILE-DEVICE-CHECKS.md` for pending physical-device acceptance. `scripts/check-wms-local.py` checks only this project's API9001/web4000, with read-only business requests and normal login/logout.

Validation: **120 backend tests**, **22 shared/client tests** and **43 browser workflows** pass. The optimized Next.js build, web/mobile lint and TypeScript, and Android/iOS JavaScript/Hermes exports pass; Alembic reports no model drift and Python dependencies are consistent. The WMS live smoke check passes on API9001/web4000. Signed native builds and physical Android/iOS acceptance remain pending.
