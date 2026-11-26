# Step 19 — Cross-module business events

Open **Business events** in the browser sidebar (`http://127.0.0.1:4000/events`), or the **Business events** button on the mobile home screen. Owners can view and manage handoffs; auditors have read access. System administrator accounts do not automatically gain operational/financial event visibility. Custom roles need `events.view` and, for settings/retries, `events.manage`. External supplier, customer and driver identities cannot administer events.

## Operator workflow

1. Open **Business events** and use **Automation settings** to select the default reservation warehouse. With no configured default, automatic reservation requires exactly one active warehouse. Both automatic reservation and delivery creation can be disabled here.
2. Perform the normal business operation in its owning module. It writes the business event in the same database transaction. No separate event submission is required.
3. Use the event/status filters to review the handoff table. **View handoff** shows readable source fields, outcome and immutable attempt history. Technical identifiers are collapsed separately in the browser.
4. Resolve the stated prerequisite in its owning module: credit hold, warehouse selection, verified delivery location, supplier contact or Finance activation. Blocked work also creates an actionable task in the common task centre.
5. Failed/blocked handoffs retry automatically with increasing delay, up to eight attempts. **Needs intervention** means automatic retries have stopped. After fixing the source, an authorized manager can choose **Retry handoff**. This starts a new attempt budget without deleting previous attempts. Processed handoffs cannot be replayed from the UI.
6. Refresh the table to inspect completion. The worker normally polls every 15 seconds while the API runs; it is not a Windows service when the API is stopped. `BUSINESS_EVENTS_SCHEDULER_ENABLED=false` disables asynchronous dispatch without discarding queued work.

Policy changes apply when pending/future handoffs are processed. A handoff skipped because its automation was disabled is recorded as processed with that outcome; switching automation back on does not replay skipped or historical transactions.

## Handoffs and safeguards

| Event | Owning service and outcome | Business controls |
| --- | --- | --- |
| `sales_order.confirmed` | Sales rechecks credit; WMS reserves available stock from the selected warehouse. | No credit override or approval is granted by the worker. Existing manual/partial reservations are preserved. Remaining shortages use the shared procurement requirement. |
| `inventory.shortage` / `inventory.shortage_resolved` | Procurement reconciles one net requirement per product/warehouse. | Existing demand/reorder/safety-stock calculations remain authoritative. Repeated refresh does not create duplicate requirements. Requisition approval and purchasing remain separate processes. |
| `po.approved` | Work service queues the supplier portal notification and/or supplier email. | Supplier must remain active/approved. No recipient leaves a blocked handoff. Email submission rechecks the supplier and PO before sending. |
| `grn.accepted` | WMS posts accepted, rejected and held inspection quantities through its inventory ledger service. | Physical stock effects execute synchronously inside the QC transaction. Any failure rolls back the QC command and its event together. Acceptance still requires putaway before saleable stock is exposed. |
| `grn.inspected` | Same controlled QC stock posting when accepted quantity is zero. | Rejection/hold-only inspection is not mislabeled as accepted goods. |
| `pick.completed` | WMS verifies full picking; packing becomes available through its existing service gate. | A partial pick does not emit completion. Packing independently rechecks quantities and reservations. |
| `packing.completed` | Logistics creates one delivery from the packed Sales Order. | Requires verified customer coordinates, fully picked stock and a valid staging warehouse. Existing deliveries are preserved. Customer pickup creates no delivery. Logistics must first use **Confirm collection terms** on the draft delivery (record zero for prepaid/credit terms, or the evidenced COD due). Run assignment is blocked until confirmed; then assign the run, driver and vehicle. COD is never inferred from an ambiguous payment-term name. |
| `delivery.completed` / `delivery.partial` | Finance synchronizes the canonical POD-based customer invoice and returns its reference. | Existing invoice source keys prevent duplicates. Tax review and Finance activation rules remain. PODs predating Finance activation require opening reconciliation. |
| `receipt.posted` | Finance returns the current customer exposure from its canonical ledger. | No second balance/cash transaction or parallel exposure counter is posted. Existing receipt allocation remains authoritative. |
| `order.delivered` | Sales updates the consumption/repeat forecast using the delivered date and evaluates due reminders/tasks. | A configured cycle or sufficient order history is required to forecast a date. A later accepted order remains the current demand anchor. Existing reminders are not duplicated. |
| `rma.accepted` | Customer Service verifies inspection of an authorized, physically accepted return, links the physical return operation and creates a resolution review task. | Receipt already exists in controlled warehouse stock. Damaged/quality-failed/unidentified goods still require review and are never made saleable by this event. The event does not choose disposition or automatically approve credit/refund/replacement. Existing resolution services retain the single traceable chain. Closure resolves the review task. |

The worker has a dedicated inactive, non-login service identity per company for audit attribution. Runtime permissions are limited to the fixed consumer operations; it has no financial or commercial approval grants. Sales owns fulfilment lifecycle writes through its service boundary; WMS and Logistics provide the validated physical trigger. Stock is changed only through WMS posting services, procurement requirements through Procurement, and receivables/exposure through Finance. Existing synchronous Finance reconciliation remains in place so an operational command does not introduce a window of duplicate or missing accounting; its event confirms the canonical result.

## Reliability, access and delivery semantics

- Immutable event envelope and append-only attempt history, with company, actor, request, source and causation references. Per-consumer mutable delivery state stores attempts, next retry, result and sanitized errors. Source keys and consumer receipts deduplicate business effects.
- Company locking serializes business commands and dispatch before consumer row locks. Consumer work runs inside a savepoint. On failure its effects roll back; the attempt and actionable task remain. A crash before commit leaves the event pending; a crash after commit leaves its processed receipt.
- The worker is **at least once**. Canonical stock/document services and processed receipts prevent repeated business postings. SMTP has a separate durable queue and stable Message-ID, but a provider accepting mail just before a process crash can cause a duplicate email on retry; inbox delivery is not guaranteed by a queued or submitted status.
- Supplier email state, attempts and errors are visible in the PO handoff detail. Portal notification emails use the existing notification outbox. Example/demo addresses are suppressed. SMTP credentials stay in local environment configuration.
- API permissions, tenant scope, external-user restrictions and optimistic versions are enforced by FastAPI. The browser proxy allowlists the fixed routes and preserves origin checks. There is no public arbitrary-event publisher or bulk historical replay endpoint.
- Existing transactions are not backfilled or replayed automatically during installation. New business commands create events. No sample balances or company masters are regenerated by this migration.
- Both browser and mobile use the same event API. Mobile supplies status filters, pagination, readable detail/history and authorized retry. Automation settings are administered in the browser. Device installation/physical-phone acceptance is separate from bundle validation.

Migration: `5bae99d4e521` (after `20261123_line_retention`). The API worker is enabled by default. Test configurations explicitly disable background dispatch and email. Update custom production roles deliberately; the installed built-in owner/auditor grants include the event permissions.

## Validation

Validated against the separate `_test` database; local application data was not used for automated tests.

- Full API regression: **267 passed** (`artifacts/step19-all-api.log`).
- Final targeted events/work/Logistics/Customer Service regression: **45 passed**, including all 17 event cases and all inspection outcomes (`artifacts/step19-final-api.log`). A subsequent targeted authorization check verifies that account administrators do not acquire operational event visibility (`artifacts/step19-access-final.log`).
- Browser: **13 distinct scenarios verified** across events, Logistics, Procurement and WMS. The existing 12 scenarios passed; the final four event scenarios, including the new collection-terms modal, passed together in `artifacts/step19-browser-events-final.log`. The final combined run had one formatting-only assertion mismatch (decimal display `100.0000` versus expected `100`); that assertion was corrected and the affected file rerun successfully.
- Shared client/utilities: **41 passed**. Workspace TypeScript and lint checks passed. Next.js production build and Expo Android/iOS exports passed.
- Verified source rollback, immutable history, deduplication, eight-attempt stop/manual retry, two concurrent workers, tenant/permission boundaries, credit holds, missing and verified delivery locations, collection-term review/version checks, full/partial POD receivables, receipt exposure and return review without automatic money/stock approvals.
- Encrypted database/attachment backups were created before and after installation. An isolated restore passed at schema `5bae99d4e521`, including **296 attachment checksums**. The temporary verification database was removed by the existing backup tool.
- Live demo-company event catalog, dashboard and list were read successfully on API port 9001 with the dispatcher enabled. Existing frontend port 4000 was retained. No historical business transactions were replayed during installation.

Opening-migration integration: the dispatcher pauses a company while its opening
project is draft or under review, retaining pending events and retry budgets.
Unfinished operational handoffs appear as reconciliation issues before cutover.
See [Step 20](STEP-20-DATA-MIGRATION.md) for validation evidence.
