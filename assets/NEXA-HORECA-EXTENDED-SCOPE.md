# Append only do not overwrite or delete or edit...just add new...if something needs to be edited create a new point and say that previous point is obselete and not relevant anymore

## Extension ES-2026-10-31-01 - Operating structure, replenishment, dashboards and maps

Recorded: 2026-10-31 (Asia/Riyadh).
Status: Extended scope for future implementation; this entry does not claim these extensions are already implemented.
Authority: User's request following Step 20. Preserve every previous entry. Future changes must be appended with a new reference and an explicit supersession statement.

### ES-001 - Existing behaviour and supersession register

Verified in the current project:

- Product Master already has reorder_level and safety_stock, purchase/sales UOM and conversion factors. Reorder settings are product-level values used when evaluating stock by warehouse; warehouse-specific policy overrides are an extension.
- WMS currently creates or refreshes a shared purchase requirement for shortages/reorder, using available stock strictly BELOW the reorder level. It does not automatically create the purchase requisition. Creating/submitting a requisition remains a separate action.
- Manual purchase requirements currently require an existing Product Master record. Free-text, non-catalogue goods/services are not yet supported by that form.
- The storefront currently restricts public catalogue access to active products marked publish_to_ecommerce and supplies a stock indicator. Configurable hide/backorder policies, with fulfilment controls, are extensions rather than assumed existing behaviour.

Supersession statements, without deleting or altering earlier specifications:

1. Any earlier specification treating the reorder result as only a purchase requirement requiring manual requisition creation is obsolete and no longer relevant as the target behaviour for replenishment-enabled catalogue stock items. ES-003 supersedes it: automatically create a traceable requisition at or below the threshold, subject to net-coverage checks and normal approval.
2. Any earlier specification using a strictly less-than reorder trigger is obsolete for the extended replenishment policy. The new trigger is inclusive: available stock <= configured reorder level, with the coverage and positive-quantity rules below.
3. Any earlier specification requiring typed latitude/longitude or silent location capture as the normal business location-entry experience is obsolete for that experience. ES-010 requires a map-based, user-confirmed selection. Device evidence for a verified visit remains distinct from a selected map pin.
4. Any earlier presentation of standalone peer-level CRM, Pricing/Commercial, Procurement, Warehouse and Logistics menus is superseded for the target navigation by ES-002. Their existing services, documents, history and access restrictions remain canonical.
5. Any interpretation that a manual requirement must always reference a catalogue SKU is obsolete for the new ad hoc/non-catalogue request path in ES-004. Existing audit history is retained.

The existing append-only instruction at the beginning of this document remains fully applicable. These statements change future target scope; they do not rewrite earlier milestone records or historical transactions.

### ES-002 - Enterprise structure and process ownership

Use the following business navigation and executive reporting structure:

| Business area | Functions and responsibilities |
| --- | --- |
| Enterprise / Control Tower | Company-wide performance, O2C/P2P progress, cash and operational exceptions; executive drill-through |
| Sales - Order to Cash (O2C) | CRM/field sales, prospects/opportunities, customer commercial relationships, Pricing & Commercial, quotations, sales orders, repeat orders and customer e-commerce channel administration; links to delivery, invoicing, receipts and credit control |
| Supply Chain | Common vertical dashboard spanning Procurement/P2P, Inventory & Warehouse/WMS and Logistics; shared demand/supply/fulfilment exception management |
| Supply Chain > Procurement - Procure to Pay (P2P) | SRM, supplier registration/onboarding and revalidation, requirements/requisitions, sourcing/RFQs, offers/comparison/award, POs, acknowledgements, ASN/inbound coordination, invoice matching and links to supplier payment |
| Supply Chain > Warehouse / Inventory | Receiving, QC, putaway, reservations, shortages, picking/packing, transfers, cycle counts, adjustments and storage mapping |
| Supply Chain > Logistics | Outbound delivery/run planning, routes, drivers/vehicles, dispatch, tracking, POD, COD, delivery failures/returns, transporters and freight |
| Finance | Authoritative AR/AP, invoicing, receipts/allocations, supplier vouchers, credit/debit notes/refunds, bank/cash/reconciliation, GST, statements, credit control and financial reporting |
| Master Data | Shared product/service catalogue, customers, suppliers, locations and supporting masters; no duplicate records owned by each module |
| Administration | Users, roles, permissions, company/FY/tax settings, sequences, process configuration, audit, integration and migration administration |
| Customer Service | Cases, complaints, returns/replacements and resolution linked to customer/order/delivery/invoice; subject to its implementation milestone |
| Approvals | Process-wise inboxes and escalation, plus an optional combined personal inbox; decisions remain linked to the originating process |

Clarifications:

- Procurement, Warehouse and Logistics belong under the Supply Chain management vertical.
- P2P is a cross-functional procurement-to-settlement process, not a synonym for all Supply Chain activity. It includes SRM; receiving/QC and Finance invoice/payment stages are linked contributions from their owning functions.
- CRM and Pricing & Commercial belong within Sales/O2C. The shared pricing engine also serves e-commerce and internal orders; nesting its menu does not duplicate commercial rules.
- O2C ends with invoicing, collection, allocation and resolution of customer credit/returns, not merely order creation. Finance continues to own accounting controls and ledgers.
- P2P ends with approved invoice settlement and reconciliation, not merely PO creation. Procurement must not introduce a second payment ledger.
- Public storefront and supplier portals remain separate, appropriately branded entry points. Internal navigation and permissions must not expose enterprise menus to portal users.
- Grouping is a navigation/reporting change over shared domain services, not a request to recreate existing transactions or databases.

### ES-003 - Automatic catalogue replenishment into purchase requisitions

For each eligible stock item and replenishing warehouse:

1. Configure auto-replenishment enabled/disabled, reorder level, safety stock, target/order-up-to quantity, preferred purchase UOM, pack rounding, minimum order quantity, supplier/lead time, required-by calculation, buyer and approval policy. Support product defaults and warehouse overrides with clear effective values.
2. Evaluate available usable stock after reservations; exclude damaged, hold, rejected and unavailable locations. Service/non-stock items must not be treated as physical inventory.
3. At or below the configured reorder level, calculate the uncovered replenishment quantity against the target. Account for outstanding requisition coverage, firm PO/inbound quantities and unmet firm demand once, with due dates/statuses made explicit. Avoid subtracting reserved demand twice or adding unreceived goods to physical on-hand.
4. Automatically create a purchase requisition in the correct company/warehouse and buyer queue for a positive uncovered quantity. Persist the supporting system requirement/calculation and link it to the requisition for traceability; users must not have to manually convert the requirement.
5. Keep normal requisition approval. Automatic creation is not automatic approval, RFQ distribution, PO release or payment. Default to an approval-pending/submitted requisition; incomplete policy or missing approver routes to a visible draft/exception queue with a reason.
6. Round quantity upward to valid purchase packs/base-UOM precision, apply minimum order quantity and record both purchase units and base units. The replenishment target must permit a positive order at the inclusive boundary; flag inconsistent configurations instead of issuing zero-quantity requisitions.
7. Do not require a preferred supplier if competitive sourcing is appropriate; otherwise missing mandatory sourcing data becomes an actionable exception. Approved/eligible supplier controls still apply to later RFQs/POs.
8. Trigger from relevant stock/reservation/demand/policy changes and a scheduled catch-up/retry sweep. Handle simultaneous commands, worker restarts and missed events idempotently.
9. Avoid repeated requisitions while active PR/PO/inbound coverage meets the need. Additional shortages may create an incremental uncovered request or adjust an editable draft according to policy; never silently alter submitted/approved requisitions or issued POs.
10. Re-evaluate cancellation, rejection, delayed inbound, QC rejection, customer cancellation and replenishment receipts. Release/rebuild coverage correctly; surplus, reduced demand or obsolete drafts require an audited action, not deletion of approved commitments.
11. Alert the buyer/manager about generated requests, configuration failures and overdue sourcing through in-app queues; configurable notifications must not bypass approval.
12. Report last evaluation, trigger quantity, calculation basis, existing coverage, requested quantity, generation source, failures and responsible users. A low-stock alert must not masquerade as a successfully generated requisition.

Do not infer enablement from reorder_level = 0 alone. Explicitly configure replenishment; a zero threshold may be valid for an enabled item, while disabled items must never generate unintended requests.

Services: retain service masters, supplier/contract terms, budgets and receipt/acceptance rules. Where needed, replenish service coverage by contract expiry, usage entitlement or calendar schedule. A service has no physical on-hand stock or warehouse reorder level.

### ES-004 - Manual/ad hoc requirements for non-catalogue needs

The primary manual purchase request experience is for one-off/non-catalogue goods or services, emergency needs and approved exceptions.

- Allow a controlled non-catalogue line: description/specification, goods/service type, category, quantity/UOM, estimated cost, purpose, needed date, receiving site or service location, requesting department/cost centre, budget/project and attachments.
- Show whether a line is catalogue or non-catalogue. Search existing masters first; suggest matches and prevent avoidable duplicate SKUs/suppliers.
- Validate goods quantities separately from service scope/milestones. Service acceptance replaces fictitious stock receiving for non-stock services.
- Route manual requirement -> requisition -> process approval -> sourcing using the same P2P document lineage and audit history.
- Require an approved canonical item/service master before stock-controlled PO/GRN/inventory posting. For genuinely one-off non-stock purchases, define an approved ad hoc line path with consistent tax/accounting classification; never create dummy stock balances or anonymous inventory SKUs.
- Do not publish ad hoc purchases to the customer storefront automatically.
- Retain an explicitly authorized exception path for manual catalogue-item requests, with justification and net-coverage checks, for emergencies, projects or disabled automation. Manual must not mean unrestricted duplicate demand, and catalogue membership must not prevent a justified exception.

### ES-005 - Catalogue, item types and one source of truth

- Distinguish internal catalogue membership/approval, stock versus non-stock goods, service type, active state, procurement eligibility and public e-commerce publication. These are separate business decisions.
- A catalogue item may be procurement-only; a valid internal SKU need not be publicly sellable. Published storefront items must be approved active catalogue items eligible for that channel.
- Use the existing canonical product/service, customer, supplier, UOM, pricing and stock services across browser, mobile, storefront and portals.
- Maintain product families/variants, UOM conversion, costs, tax classification, supplier lead times and location references consistently across replenishment, sales and purchasing.
- Record migration/backfill and default rules for new classification fields; existing records must not be unexpectedly published, replenished or hidden solely because a new default was introduced.

### ES-006 - Shared sales-order and purchase-order progress tracking

Provide searchable list, timeline and dashboard drill-through views with current stage, stage timestamps, elapsed time, SLA/due date, next action, owner, blockers, approvals and linked documents.

Sales/O2C lineage:

Prospect/opportunity -> quotation/revisions/approval -> Sales Order -> commercial/credit release -> reservation/shortage -> picking -> packing -> dispatch/delivery/POD -> invoice -> receipt/allocation -> closure, with cancellation, partial delivery, backorder, returns and credit/refund branches.

Procurement/P2P lineage:

Demand/automatic or manual requirement -> requisition/approval -> RFQ -> supplier offers/comparison -> award/approval -> PO/approval -> acknowledgement -> ASN/inbound tracking -> GRN -> QC/accepted/rejected/hold -> putaway or service acceptance -> supplier invoice/three-way match -> approved payment -> reconciliation, with cancellation/shortage/rejection/dispute branches.

- Show quantities and values at line level: ordered, reserved, picked, packed, shipped, delivered, invoiced, paid/allocated and remaining for sales; requested, requisitioned, ordered, advised, received, accepted, rejected, put away, invoiced, paid and remaining for purchasing.
- Keep payment, delivery and operational statuses distinct. A partially received PO is not fully complete because one invoice was paid; an invoiced SO is not collected until receipts are allocated.
- Support partial shipments/receipts/invoices/payments, multiple documents per line and links back to the original demand.
- Define cancellation, hold, reopening and final closure rules. Do not replace existing authoritative lifecycle states with a single ambiguous percentage.
- Compute progress from source transactions, with clear denominators and units. Record derived-status rules and stale/late-source indicators.

### ES-007 - Role-specific dashboards and enterprise control tower

Shared dashboard behaviour: company/date/territory/executive/customer/supplier/warehouse filters where permitted; drill-through from every actionable metric to its contributing records; aging/SLA exceptions; owners and next actions; current-as-of timestamp; refresh and reconciliation indicators; export subject to permissions. Permission scope must apply to totals and exports as well as underlying lists.

| Dashboard / audience | Required coverage |
| --- | --- |
| Enterprise dashboard / owner and executive leadership | Sales/bookings versus target, fulfilled/invoiced sales, pipeline, SO/PO progress, revenue/margin, collections/AR aging/credit exposure, AP/due payments, stock value/availability, procurement commitments, fulfilment/backorders, cash/working capital, service and approval exceptions |
| Sales dashboard / sales director or top sales executive | Team/territory targets and achievement, pipeline/conversion, activities/visits/follow-ups, quotations awaiting action, commercial exceptions, SO stage/aging, fill/backorder status, delivery commitments, margin/discount approval, customer credit and collections |
| Supply Chain dashboard / vertical head | Integrated demand versus stock/inbound supply, shortages and uncovered demand, auto-requisition exceptions, procurement lead times, inbound/warehouse/dispatch bottlenecks, delivery service, capacity utilisation, supplier and transporter performance, cross-functional escalation |
| Procurement dashboard / procurement director or head | Requirements/requisitions by source and age, approval queue, RFQ/offer/award progress, committed/open PO quantities/value, acknowledgement and inbound delays, expected receipts, supplier performance, invoice match disputes, due-payment coordination and sourcing exceptions |
| Warehouse dashboard / warehouse manager | On-hand/reserved/available/hold/damage, shortage and reorder exposure, receipts/QC/putaway queues, pick/pack/dispatch workload, transfers, count/adjustment exceptions, storage occupancy and stock age/expiry where supported |
| Logistics dashboard / logistics head | Today's dispatches and delivery runs, driver/vehicle allocation, stops, in-transit/late/partial/failed deliveries, POD gaps, returns, COD reconciliation, transporter freight and OTIF/fill/cost metrics |
| Finance dashboard / finance head | AR/AP aging, collections/allocations, credit holds, supplier payment obligations, cash/bank/reconciliation, GST exceptions, inventory/GRNI/transit reconciliation and working capital |
| Individual/operational views | Assigned executive prospects/orders, buyer requests/POs, warehouse tasks and driver routes; personal scope must not imply access to enterprise totals |

Sales top-level executive means a leadership permission scope, distinct from an individual field-sales executive role. Supply Chain leadership does not automatically receive permission to approve Finance transactions or reveal restricted bank details.

### ES-008 - Today's incoming stock and today's outgoing stock

Use company/warehouse timezone and business-date filters, configurable shifts/cutoffs and explicit expected versus actual sections.

Incoming: due POs/ASNs, inter-warehouse inbound transfers, expected arrival window, supplier/carrier, warehouse/receiving area, quantities/UOM, receipt shortage/damage, arrival, GRN, QC and putaway status, late/missing ASN exceptions and responsible receiver.

Outgoing: packed SOs/delivery commitments, pick/pack queues, dispatch plans, warehouse transfer departures, vehicle/driver/run, quantities/UOM, allocated staging/dispatch area, actual departure and remaining dispatch workload.

- Link incoming supply to shortage/backorder demand and outgoing commitments where allocation exists.
- Drill into the PO/ASN/GRN, SO/delivery/run or transfer rather than creating dashboard-only documents.
- Separate booked/planned quantities, physical stock movement and customer delivery/POD. Avoid counting a warehouse transfer as both a customer sale and unrelated replenishment.
- Show overdue carry-forward, rescheduled and unscheduled exceptions alongside today's workload; do not hide yesterday's unreceived goods or unshipped orders.

### ES-009 - Storage area mapping, capacity and location drill-through

- Provide an interactive warehouse layout: warehouse -> zone -> rack -> bin, with separate receiving, dispatch, returns, hold and damage areas. Support a configurable 2D layout initially and accessible list/table fallback.
- Statuses: vacant, partially occupied, full, blocked/inactive and capacity unknown. Use a legend, counts and filters; do not rely only on colour.
- A location with zero eligible physical contents can be vacant only if it is usable. A location with some contents is not necessarily full. Full requires configured capacity/compatibility rules.
- Capture capacity basis and units: pallet/carton positions, volume, weight or another configured measure; capture product dimensions/packing attributes where required. Support mixed-SKU restrictions, segregation, reserved inbound capacity and overflow.
- Unknown capacity must be labelled unknown, not guessed full or vacant. Hold/damage/blocked locations must not appear available for normal putaway just because usable stock is zero.
- Clicking a location opens its storage detail: hierarchy, capacity and remaining capacity, SKU/variant quantities, UOM, lots/batches/expiry where implemented, stock buckets, reservations, ledger/movement history and open tasks.
- Putaway, transfer, count and adjustment actions from the location use the existing permission-controlled forms and auditable stock services. No direct editing of stock totals from a map.
- Occupancy and stock views must refresh after relevant committed movements and show stale/offline state.
- Treat geographic site maps and internal warehouse storage layouts as different map types; a GPS coordinate does not define a rack/bin position.

### ES-010 - Map-based business location selection and field calls

- Replace coordinate typing in normal forms with a shared map picker across customer/delivery addresses, prospects, supplier/warehouse sites and applicable CRM/delivery planning screens on browser and mobile.
- Support address/place search, zoom/pan, pin placement/dragging, address preview and explicit Confirm location. Store the confirmed coordinates, address, precision/source, actor and timestamp behind the scenes.
- Start from the selected address/territory or previous pin. Current location is an explicit optional action with device permission; do not silently capture GPS when recording a daily call or opening a form.
- Daily calls/visits must allow the executive to choose the customer/prospect and confirm its location on the map. Preserve the saved master location separately from the location associated with a particular visit; changing a visit pin must not silently move the customer master.
- Separate planned/user-selected pin from device-observed position. A manually placed pin alone is not proof of physical attendance or a GPS-verified visit/POD.
- Where a workflow requires physical verification, offer an explicit permitted check-in/evidence action and validate device position, accuracy, age and distance against the saved site. If device evidence is declined/unavailable, record manual/unverified status and route any policy exception for review rather than falsely marking it GPS verified.
- Validate required pin selection, ambiguous addresses, invalid locations and excessive distance. Show useful errors and controlled offline/manual address fallback; never default a missing location to 0,0.
- Apply role controls, reason/audit and revalidation to master-coordinate changes. Restrict and retain location evidence according to company policy.
- Select map/geocoding provider, licensing, coverage, usage limits and key configuration during implementation; keep server/client secrets appropriately separated. Background tracking is a separate opt-in scope, not an implicit consequence of a map picker.

### ES-011 - Process-wise approvals and escalations

- Provide separate approval queues for Sales/commercial exceptions, customer credit, purchase requisitions, sourcing awards, POs, supplier onboarding/document/Finance validation, stock adjustments/count variances, expenses, supplier invoice/match/payment, customer notes/refunds, COD/freight, returns/service resolution and migration cutover as applicable.
- Each queue shows document/line, originating process, amount/quantity, reason, requester, relevant evidence, stage, approver, due time and prior decisions; open the actual source record for review.
- Configure approval matrices by process, company, amount/value, margin/discount, risk, territory/warehouse and role limits. Support multi-stage approval, delegation/substitution, escalation and notifications with audit.
- Preserve maker-checker separation and existing supplier onboarding/Finance independent-review controls. A combined personal inbox aggregates assigned work; it must not create universal approval authority.
- Rejected/returned/resubmitted and materially revised documents must follow explicit version/reapproval rules. Prevent stale or duplicate decisions and bypass through another channel.

### ES-012 - Storefront catalogue eligibility and out-of-stock policy

- Display only approved, active, sellable internal-catalogue items explicitly published to that storefront/channel. Exclude ad hoc/non-catalogue, inactive, blocked, unpublished and unsuitable service items unless a separately configured service-selling flow exists.
- Configure out-of-stock policy at store level with controlled item overrides: Hide unavailable item, Show unavailable without checkout, or Allow backorder. Hide/backorder are alternatives governed by configuration, not simultaneous promises.
- Base availability on eligible fulfilment warehouses, usable stock and reservations; exclude QC hold, damage and restricted locations. Public indicators must not reveal confidential warehouse quantities unless explicitly allowed.
- For backorders, disclose unavailable quantity, estimated/unknown lead time, expected dispatch date where reliable, fulfilment policy and any payment/credit implications before customer confirmation. Do not promise an unconfirmed inbound date as guaranteed stock.
- Support split fulfilment of available/backordered quantities or wait-for-complete policy, cancellation and changes to expected dates; notify the responsible team/customer through configured channels.
- Checkout must recheck catalogue/publication eligibility, available quantity, backorder policy, shared pricing/tax, credit and delivery terms on the server. A saved cart or offline draft must not bypass current rules.
- Backorders create the same canonical Sales Order with explicit uncovered demand and link into replenishment/procurement. They must not create negative physical stock, duplicate orders, duplicate requisitions or invented reservations/dispatches.
- Replenishment receipts must allow controlled allocation to waiting orders according to priority; expose the link to Sales, warehouse and the customer's order progress. Revalidate product delisting and backorder cancellation against existing commitments.
- Services, if sold later, use service availability/capacity/booking rules, not a fictitious stock indicator.

### ES-013 - Shared implementation and reporting foundations

- Reuse AppShell, shared table/create-action/modal forms, tabs, reference autocomplete, validation, audit and browser/mobile API contracts. Add common map/location pickers and status timelines rather than page-specific variants.
- Define process/domain events and stable references for demand changes, PR generation, PO/inbound updates, inventory changes, POD and settlements. Use retries, idempotency and visible failures; cross-module events must not duplicate transactions.
- Establish KPI definitions and reconciliation: available versus on-hand, inventory position versus physical stock, booked versus invoiced sales, revenue versus collections, PO commitments versus AP, expected versus actual movement, OTIF denominators, partial progress and occupancy basis.
- Dashboards must query/reconcile against the authoritative transaction services. Add reporting read models/aggregation where needed without introducing a second operational ledger or manually maintained totals.
- Apply company isolation and least-privilege role/territory/warehouse scope across navigation, endpoints, background jobs, dashboards, exports and map drill-through. Audit privileged changes.
- Use company timezones and explicit as-of times. Provide pagination/filtering, reasonable refresh/performance targets and clear stale/offline states; financial approvals and stock commitments remain server validated.
- Extend realistic demo data and migration for item classification, per-warehouse replenishment, capacities/layouts, backorder policies, executive roles, process approvals and map locations. Include full/partial/vacant/blocked/unknown bins, covered/uncovered shortages, late inbound/outbound and approved/rejected workflows.

### ES-014 - Delivery order and acceptance criteria

Implement these extensions in reviewable increments, preserving completed modules:

1. Confirm target navigation, canonical item/service/catalogue classification, role scopes and KPI/status definitions.
2. Add warehouse replenishment policies, net-coverage calculation and idempotent automatic requisitions; add non-catalogue/manual request and service-acceptance paths.
3. Deliver shared order/PO progress timelines and operational incoming/outgoing views, then reconcile function dashboards, Supply Chain dashboard and Enterprise/O2C/P2P reporting.
4. Add capacity/layout masters and interactive storage mapping with location drill-through.
5. Roll out the shared map picker and explicit verified-versus-manual location evidence behaviour.
6. Add storefront hide/backorder policies, canonical SO demand linkage, allocation and customer progress visibility.
7. Apply process-wise approval matrices/escalations and role navigation consistently, extend sample data, and complete browser/mobile acceptance.

Minimum acceptance examples:

- With available stock equal to the enabled reorder level, one uncovered positive requisition is generated in valid UOM packs and enters normal approval. Replayed/concurrent events create no duplicate; an existing covered PR/PO prevents over-ordering.
- Missing policy/approver, disabled replenishment, cancelled commitments, rejected receipts and changed demand produce the correct recalculation or visible exception. A service does not generate physical-stock replenishment.
- A non-catalogue good/service can be requested and approved with specifications and budget context without inventing stock; an eligible inventory purchase is mapped to an approved canonical SKU before stock posting.
- SO and PO timelines show partial quantities, blockers and the exact related documents through collections/payment; dashboard totals reconcile to those records and respect user scope.
- Today's incoming/outgoing pages use the warehouse business date and retain overdue exceptions. Supply Chain leadership can identify a shortage, its incoming PO and the blocked outbound customer commitment in one drill-through chain.
- Clicking vacant/partially occupied/full/blocked/unknown storage areas opens the correct bin. Capacity and stock totals reconcile; zero stock in an inactive location is not reported as usable capacity.
- An address can be selected and confirmed on a map without coordinate typing or silent capture. A user-selected pin cannot be presented as device-verified attendance/POD.
- Storefront hides non-catalogue/unpublished items and enforces the selected unavailable-item policy at both display and checkout. Allowed backorders remain normal SO demand and never produce negative stock or duplicate procurement.
- Approval queues are process-specific and preserve independent review, limits, escalation and audited revision/reapproval. Sales or Supply Chain leadership does not implicitly gain unrestricted financial approval.

Scope boundary: this append records the agreed extended target and the identified implementation gaps. It does not mark the extensions delivered, does not advance Steps 12-19 automatically, and does not replace any existing source transaction or ledger.


## Extension ES-2026-10-31-02 - Distinct SRM and Purchasing/P2P within Supply Chain

Recorded: 2026-10-31 (Asia/Riyadh).
Status: Approved scope refinement for future implementation.
Authority: User explicitly approved the SRM/P2P refinement and its addition to this document.

### ES-015 - Supersession of the earlier SRM-inside-P2P grouping

The ES-002 table row labelled "Supply Chain > Procurement - Procure to Pay (P2P)" and the accompanying statement "It includes SRM" are obsolete and no longer relevant ONLY insofar as they place all SRM functionality inside the Purchasing/P2P functional area. This entry supersedes that hierarchy and its ownership interpretation.

The replacement is: Supply Chain is the management vertical; Supplier Management & Sourcing (SRM) and Purchasing (P2P workspace) are distinct peer functional areas within it, alongside Warehouse/Inventory and Logistics. P2P remains a cross-functional process rather than the name of every supplier-related capability.

All previously listed supplier, sourcing, purchasing, warehouse, logistics, Finance, dashboard and approval capabilities remain in scope. No functionality, audit history, canonical master or transactional link is removed. Other provisions of ES-001 through ES-014 remain applicable unless expressly refined below.

### ES-016 - Refined navigation and functional responsibilities

```text
Enterprise / Control Tower
Sales / O2C
Supply Chain
  Supply Chain Executive Dashboard
  Supplier Management & Sourcing / SRM
    Supplier registration, onboarding and qualification
    Compliance, revalidation and supplier relationship/performance
    Strategic sourcing, RFQs and supplier collaboration
    Supplier offers, comparison and award recommendation/approval
    Approved source and commercial-agreement references, where applicable
  Purchasing / P2P workspace
    Automatic replenishment and manual/ad hoc demand
    Purchase requisitions and approvals
    Purchase orders, approvals and supplier acknowledgements
    PO progress, ASN/inbound coordination and receipt visibility
    Invoice-match exceptions and payment-status visibility
  Warehouse & Inventory / WMS
    Receiving, GRN, QC, acceptance and putaway
    Storage mapping, stock, reservation, picking and packing
    Transfers, cycle counts, adjustments and hold/damage
  Logistics
    Dispatch, routes, drivers, vehicles and transporters
    Delivery tracking, POD, COD, returns and freight
Finance
  Supplier invoices, AP and financial approval/posting
  Supplier payment vouchers, settlement and bank reconciliation
  Existing AR, credit control, GST and other Finance functions
Master Data
Administration
Customer Service
Process-wise Approvals
```

This is a business navigation structure over the existing shared services. It does not require separate installations or disconnected applications. Existing supplier/customer portals remain role-scoped external entry points, independent of the internal menu arrangement.

### ES-017 - Shared process handoffs without duplicated ownership

- SRM owns the supplier relationship, onboarding/qualification and sourcing workflow. Legal supplier identity and supporting masters remain canonical shared Master Data; bank evidence and restricted financial details retain Finance validation/access controls.
- Purchasing owns requisition processing, PO creation/release and purchase follow-through. It consumes approved supplier/source/award information from SRM and does not repeat supplier onboarding or create a second supplier master.
- A requisition can use an existing approved source/agreement when policy permits. Where new sourcing is required, Purchasing requests an SRM sourcing event; SRM returns the approved award/source reference for PO creation. Not every repeat purchase requires a new RFQ.
- Warehouse owns physical receiving, GRN, QC, stock acceptance and putaway. Purchasing and SRM display those source facts and exceptions; they do not independently mark stock received or create another inventory ledger.
- Logistics owns the applicable transport/dispatch/delivery events. ASN and expected arrival information remain linked to the originating PO and supplier advice, without duplicate inbound documents in each workspace.
- Supplier invoice capture may originate from the supplier portal or an authorized internal workflow. PO/GRN/invoice matching links the original purchasing and receiving evidence; Finance owns the linked payable, accounting approval/posting, payment and reconciliation. Procurement visibility must not introduce a second AP/payment ledger or manual re-entry of the source invoice.
- P2P progress links requisition -> approved source or sourcing outcome -> PO -> receipt/service acceptance -> invoice matching -> Finance settlement/reconciliation. Earlier strategic sourcing and supplier lifecycle work can be shown as related context; the broader sourcing-through-payment view may be labelled Source to Pay (S2P).
- Each handoff carries company, source document/line, quantity/UOM, value, status, version and responsible owner. Returns, shortages, disputes, revisions and cancellations propagate as linked exceptions with audit and idempotency.

### ES-018 - Dashboard and approval refinement

Refine ES-007's combined procurement reporting into distinguishable functional views:

1. SRM & Sourcing dashboard: onboarding/qualification and expiry queues, supplier capability/compliance/risk exceptions, sourcing/RFQ stages, response coverage, offer comparison, awards and supplier quality/delivery/commercial performance.
2. Purchasing dashboard: automatic requisition generation/coverage and failures, manual demand, PR/PO approvals, purchase commitments, acknowledgement, expected/late inbound, receipt/match exceptions and linked payment progress.
3. Supply Chain Executive Dashboard: consolidated SRM, Purchasing, Warehouse and Logistics measures, with cross-functional bottlenecks and drill-through to the responsible source workflow.
4. Enterprise and Finance dashboards retain their existing scope. An authorized procurement head may see both SRM and Purchasing dashboards or a combined landing page, while the underlying measures and responsibilities remain identifiable.

Maintain separate process-wise approval queues and permission limits for supplier onboarding/qualification, sourcing awards, purchase requisitions, POs, warehouse adjustments and Finance invoice/payment decisions. A shared Supply Chain heading or executive dashboard is not blanket approval authority. Preserve maker-checker and independent onboarding/Finance reviews across all entry points.

### ES-019 - Acceptance of the refined structure

- SRM & Sourcing, Purchasing, Warehouse and Logistics are discoverable peer areas under Supply Chain, each with appropriate role-scoped navigation and dashboard access.
- One supplier can be onboarded in SRM, selected in sourcing, referenced by Purchasing, received against by Warehouse and paid by Finance without duplicate supplier records or manually recreated transactions.
- A requisition awaiting sourcing opens its linked SRM event; an approved award opens the resulting PO; a PO opens its authoritative GRN/QC and invoice/payment progress.
- A repeat purchase can use an approved source according to policy without restarting onboarding or unnecessarily creating a fresh RFQ.
- Functional dashboards reconcile to their source records. The Supply Chain executive can follow a supplier or sourcing delay through inbound shortage and customer fulfilment impact, subject to access controls.
- Users cannot gain another function's restricted actions or bank/accounting data merely by receiving Supply Chain reporting access.

Implementation note: apply this refinement when executing the navigation, ownership, dashboard and approval portions of ES-014. This append records the approved target; it does not claim the application menus or modules have already been restructured.


## Extension ES-2026-10-31-03 - Nearby business discovery, map-to-prospect capture and traffic-aware sales visit planning

Recorded: 2026-10-31 (Asia/Riyadh).
Status: Extended scope for implementation, subject to provider capability/licensing and configuration.
Authority: User requested map-based capture of previously unknown prospects and automatic visit planning for an assigned portfolio of approximately 300 prospects/customers.

### ES-020 - Discover businesses outside the existing CRM database

- Add Discover nearby businesses within Sales > CRM / Field Sales, available in the mobile app and browser according to role and territory policy.
- Discover establishments from an approved external maps/business-data API, not only prospects already stored in NexaHORECA. Support restaurants, cafes, hotels, caterers and other permitted HORECA business categories supported by the selected provider.
- The user chooses a location/area on the map and a search radius, or explicitly requests current location with permission. Opening the screen must not silently capture or continuously track location.
- Display provider-permitted establishment details, map markers and a list/card view. Make source, attribution, result freshness and unavailable details clear. Do not imply complete coverage of every business in the locality.
- Distinguish an external discovery result from an existing CRM prospect/customer. Use permitted stable provider IDs and independently held identity/contact data for duplicate checks; show existing assigned owner/status rather than creating another record.
- Apply assignment and discovery-area policies without assuming the right to perform restricted analysis on a provider's coordinates. Provider-specific permitted uses must be checked before implementing territory geometry or derived analysis.
- API credentials, billing, quotas, permitted geographic coverage, attribution and usage monitoring are implementation prerequisites. No screen scraping or unrestricted bulk extraction of map listings.

### ES-021 - Add prospect from a map marker after a field visit

Target interaction:

Discover nearby -> select establishment marker -> view details -> visit/contact establishment -> Add prospect -> confirm establishment/location -> enter contact and commercial details -> duplicate check -> save canonical CRM prospect -> record visit/outcome/next action.

Capture form:

| Information | Capture behaviour |
| --- | --- |
| Establishment/business name | Prefill from an approved source only when persistent CRM use is licensed; salesperson verifies spelling/identity |
| Address/locality | Prefill where permitted; user confirms or supplies independently verified address |
| Establishment map location | Prefill/select a map pin where permitted; confirm actual entrance/site and keep location provenance |
| Classification | Suggest an available business category where permitted; user confirms restaurant/cafe/hotel/caterer/other |
| Contact person | Salesperson enters the person's name and, where useful, designation |
| Contact details | Salesperson enters phone/mobile and additional contact numbers if applicable |
| Email | Not required to create the prospect; do not force a placeholder email or require email as the contact identifier |
| Monthly business potential | Salesperson enters estimated monthly addressable purchasing potential in INR/month, with optional product/category interests and the basis of the estimate |
| Territory / assigned executive | Default from authorized assignment policy; warn and route exceptions for manager review |
| Visit / follow-up | Capture notes, interest/outcome, next action and follow-up date using existing CRM workflows |

Additional behaviour:

- Provide a single Add prospect action from the selected marker/card and a short, shared form. The form must not require typing latitude/longitude.
- Allow a quick local/server draft when a contact person, phone or potential is not yet known, clearly marked incomplete. Do not invent missing details. Normal qualification rules must identify the missing information before treating it as a fully qualified lead.
- Treat monthly potential as an executive estimate of addressable purchasing business, not as verified establishment turnover or a figure supplied by Google. Keep estimated/verified/unknown status, currency, assessment date and assessor. Potential indicators must explain their basis and must not derive restricted content from a provider's data.
- One establishment can have multiple named contacts and branches. Handle branch identity and reused phone numbers without automatically merging separate sites. A no-email prospect is valid.
- Require duplicate checking on final save and synchronization. Matching an existing record opens that record or requests an authorized reassignment/link; retries, offline drafts and two users capturing the same place must not create uncontrolled duplicates.
- Record the source, permitted external reference, creator, capture time, independently verified fields and field-level provenance where needed. A user-confirmed Google field does not automatically become unrestricted first-party data.
- Keep saved establishment location separate from device-observed visit evidence. A map pin or Add prospect click must not automatically record GPS-verified attendance/visit completion.
- If offline capture is supported, queue the salesperson's independently collected data and permitted references only. Indicate pending synchronization and resolve identity/ownership conflicts on reconnect. Do not cache provider data beyond its allowed retention.

Provider licence boundary:

Google Places supports nearby discovery, but its storage, derived-content and listings/directory restrictions must be checked for this CRM capture use case. Do not implement unconditional permanent copying of Google business names, addresses or coordinates. Obtain suitable permission/licensing or use a provider that explicitly licenses persistent CRM/prospect use. If a field cannot legally be retained, keep only permitted references/live display and have the salesperson independently collect the CRM information; a confirmation checkbox alone does not remove the provider restriction. This qualification limits data sourcing, not the intended simple map-to-prospect user experience.

### ES-022 - Automatic portfolio coverage and visit/beat planning

Support an assigned portfolio of approximately 300 prospects/customers per salesperson, with configurable capacity beyond that acceptance baseline. Planning has two distinct stages:

1. Coverage scheduling: select which accounts are due on each day/week/month according to business priorities and required visit frequency.
2. Route sequencing: order that day's feasible stops using road-network travel times and traffic estimates, start/end locations, appointments, visit durations and working hours.

Do not attempt to place the entire 300-account portfolio into one day's route or one navigation request. A nearby search or a simple nearest-distance sort is not a complete visit-planning engine.

Planning inputs:

- Salesperson's confirmed residence location as the default start, captured through the shared map picker. Allow an authorized alternative start such as office, warehouse, meeting point or an explicitly chosen current position.
- Configurable end location: residence, office or final visit. Define whether commuting time is included in working-hour, distance and expense measures.
- Assigned and eligible prospect/customer site coordinates, entrance/service location where relevant, confidence/verification and missing-location exceptions.
- Working days, shift start/end, breaks, holidays, leave, travel mode supported in the locality and maximum daily work/travel/visit limits.
- Account priority/class, monthly business potential, visit frequency, last actual visit, next due date, mandatory follow-ups, repeat-order/collection tasks and customer commitments.
- Appointment/customer availability windows, closed days, expected visit duration by activity/account type and any fixed/locked stops.
- Urgency, executive/territory eligibility, existing published plans and optional grouping of suitable nearby visits to avoid unnecessary cross-city travel.

Required behaviour:

- Generate a proposed rolling coverage calendar and daily ordered visit plan. The plan must balance account coverage and commercial priority with travel time; it must not repeatedly exclude lower-potential or more distant accounts that are due.
- Use road travel time/distance and traffic-aware estimates for the intended departure time. Straight-line proximity may be an allowed preliminary filter but is not the final route or ETA calculation.
- Incorporate expected traffic for future planning and refresh relevant current traffic near departure/during the day where the provider supports it. Display when estimates were calculated and make traffic-data limitations explicit; do not promise exact Google Maps ETAs or guaranteed arrival times.
- Respect appointment windows, service/visit durations, breaks, shift boundaries and the journey to/from the configured start/end. Include sensible buffers and flag infeasible appointments or overtime instead of silently violating constraints.
- Use an optimizer/solver suited to the selection and sequencing problem, with traffic-aware routing support or a validated routing/optimization combination. A map display API alone does not create the visit plan.
- For large portfolios, partition/schedule appropriate daily candidate sets and handle provider matrix/waypoint/request limits, timeouts, quotas and costs. Do not assume 300 x 300 travel estimates can be requested as one unrestricted API call.
- Allow policy-controlled automatic publication for routine plans or manager review before publication. In either case, distinguish proposed, approved/published, changed, in progress and completed plans, with a version and generation reason.
- Link generated stops to the existing Daily Work Plan and CRM visit records; do not maintain a second independent visit/task database. Regeneration must update eligible future work idempotently and avoid duplicate calls or visits.
- Show unscheduled/deferred accounts, missed frequency targets, inaccessible locations and reasons. Invalid/missing coordinates go to a correction queue rather than being routed to a guessed location.
- Record the planning inputs/policy version and an explanation for scheduled priorities, while retaining provider-derived route data only for its licensed duration.

### ES-023 - Daily route execution, replanning and residence privacy

Mobile day view must show the ordered stops on a map and timeline, establishment/contact, purpose, appointment window, estimated arrival, visit duration, expected travel time/distance, next action and navigation launch.

- The salesperson can accept the published plan, start the day, open navigation for the next leg, check in explicitly, record outcome/notes and finish the visit through the existing CRM attendance/visit flow.
- Replan remaining uncompleted stops when traffic, an overrun, a cancellation, customer unavailability or a new urgent visit materially changes the day. Ask for confirmation or follow a configured manager-approved policy; do not silently move confirmed appointments.
- Preserve completed visits, actual timestamps, locked commitments and manual overrides. Record why the order changed and show the new ETAs/deferred stops; do not rewrite completed visit history.
- Provide controlled skip, reschedule, replace and manual reorder actions with reasons, permission checks and constraint revalidation. Repeated refresh/replan requests must not duplicate tasks.
- Support directions/navigation in the chosen provider application or a permitted integration. Background location tracking is not required to generate the plan and is a separate, explicit opt-in capability.
- A residence coordinate is private employee data: restrict access to the employee and authorized planning roles/services, minimise disclosure in dashboards/exports, and never expose it to customers/suppliers or other salespeople by default. A public meeting point can be used instead.
- Show a stale/offline itinerary and the last successful route update when network/traffic services are unavailable. Offline navigation depends on provider capability; the system must not claim current traffic while offline.

### ES-024 - Integration, cost controls and acceptance

- Add discovery, prospect capture, coverage planning and visit execution under Sales > CRM / Field Sales, with shared master forms/map components, process permissions and company isolation on browser/mobile.
- Extend Sales leadership reporting with planned versus completed visits, portfolio coverage by frequency, overdue/unscheduled accounts, potential covered, travel versus visit time and plan adherence. Separate estimated travel from actual observations.
- Configure approved providers separately for business discovery/data retention, geocoding, map rendering, road routing/traffic and optimization. One provider need not license every use case; display/storage rules must hold for each data source.
- Keep API secrets server-side where required, restrict client keys, impose per-user/company quotas and spending alerts, and request only needed fields/routes. Provider billing and activation require explicit project/account configuration; this scope entry does not authorize purchasing API services.
- Evaluate supported Indian travel modes/coverage, routing constraints, look-ahead horizons, optimization limits and pricing during implementation. Verify traffic-adjusted feasibility rather than assuming a provider's optimization checkbox guarantees every appointment remains achievable.

Acceptance examples:

1. An executive finds an establishment absent from CRM through an approved external source, taps Add prospect on its marker, confirms permitted prefilled establishment/address/location data, enters contact person/phone and monthly potential, and saves without an email address.
2. Restricted/unlicensed provider fields are not permanently copied; permitted source references and independently obtained CRM data have clear provenance. Existing-place matching and repeated/offline submissions do not create duplicate prospects.
3. With approximately 300 assigned accounts, the planner produces a feasible multi-day coverage calendar and daily routes from the employee's configured residence or alternative start, respecting visit frequencies, appointments, working hours, breaks and traffic-aware road travel.
4. Traffic-aware travel estimates can change the proposed order or ETA compared with straight-line proximity. Overruns and blocked routes cause a visible, controlled replan of remaining work, with deferred accounts and reasons.
5. Generated stops are normal CRM work-plan entries. Completed visits remain immutable history, appointment changes are controlled, and the residence location remains private.
6. Missing coordinates, unavailable traffic, quota exhaustion and infeasible schedules produce useful exceptions/fallbacks rather than fabricated routes, unsupported current-traffic claims or duplicate plans.

Technical references checked on 2026-10-31:

- Google Places Nearby Search: https://developers.google.com/maps/documentation/places/web-service/nearby-search
- Google Places storage/attribution policy: https://developers.google.com/maps/documentation/places/web-service/policies
- Google Maps Platform usage restrictions: https://cloud.google.com/maps-platform/terms
- Google Routes traffic options: https://developers.google.com/maps/documentation/routes/traffic-opt
- Google Route Optimization request/traffic estimation: https://developers.google.com/maps/documentation/route-optimization/reference/rest/v1/projects/optimizeTours
- Google Route Optimization time windows and visit durations: https://developers.google.com/maps/documentation/route-optimization/time-windows
- Google Routes matrix limits: https://developers.google.com/maps/documentation/routes/compute_route_matrix

Scope boundary: these are approved functional extensions and feasibility requirements, not a claim that external discovery, map-to-prospect capture or automatic traffic-aware portfolio planning is already implemented or that a data-provider licence has been obtained. ES-010's distinction between selected map locations and verified device evidence continues to apply.


## Extension ES-2026-10-31-04 - Thirty-day coverage, route alternatives, master-data approval and external portal subdomains

Recorded: 2026-10-31 (Asia/Riyadh).
Status: User-directed extended scope for implementation.
Authority: User clarified the 300-account/30-day plan, mandatory duplicate checks with two master-data approvers, and external SRM/Logistics access through subdomains.

### ES-025 - Thirty-day account coverage and comparable route alternatives

Refine ES-022 with the explicit target: cover 300 assigned customers/prospects over a 30-day planning horizon, approximately ten visits per available working day when the horizon contains 30 available visit days.

- Distinguish calendar days from available working/visit days. If weekends, holidays or leave reduce the available days, calculate and display the required average (300 divided by available visit days), feasible capacity, coverage gap and any needed extension/reassignment. Do not silently claim ten visits per day will cover all 300 within fewer than 30 visit days.
- Default to one required visit per account per cycle for this scenario; additional follow-ups and frequency rules can require more than 300 total visits. Report unique-account coverage separately from visit count.
- Group accounts into feasible daily areas and balance the daily workload against appointments, commercial priority and due visits. Approximately ten visits is a target; the optimizer must not overload a day to meet an arbitrary count when travel and visit durations make it infeasible.
- Start each day at the salesperson's configured residence or approved alternative. Apply the configured end location, working hours, travel mode, breaks, appointment windows and visit duration. Include first/last-leg travel and clearly label the commute policy.
- Offer two comparable proposed daily plans for the same selected stops, start/end, departure time and constraints:
  1. Distance-first plan: minimize road travel distance, with estimated traffic-aware travel time and total working time displayed.
  2. Time-first plan: minimize estimated traffic-aware travel time, with road distance and total working time displayed. Waiting/service time must remain visible; policy can additionally optimise overall day duration.
- Display a side-by-side comparison: stop sequence, total kilometres, estimated travel hours/minutes, customer visit time, waiting, breaks, overall elapsed time, expected finish, arrival windows and any violated/deferred constraints. Show per-leg distance and time and cumulative arrival/departure at each stop.
- Make any different stop selection explicit. If one plan must defer or replace an account, do not present the result as a like-for-like faster/shorter route without highlighting the coverage difference.
- The two alternatives may be identical. Do not manufacture a longer/different route just to fill a comparison card. Label the recommendation and the trade-off when the fastest route is longer in distance.
- Allow the salesperson/authorized manager to choose an alternative, lock commitments, publish the daily plan and launch navigation. Store the chosen objective, source estimates, as-of time, planning version and audit reason for overrides.
- Compute road routes rather than straight-line sequences. Use predicted traffic for future departures and refresh current/relevant traffic near departure or on controlled replanning. An estimate is not a guaranteed globally shortest route or guaranteed arrival time.
- Report monthly unique accounts due/planned/visited/missed/deferred, planned versus actual kilometres/time, visit productivity and residual coverage. Replanning must preserve completed visits and avoid repeatedly starving distant accounts.

This extends ES-022/ES-023. The detailed user-requested shortest-distance versus shortest-time comparison is now mandatory target functionality, subject to provider-supported travel modes and optimization constraints.

### ES-026 - Mandatory duplicate checking, optional email

Clarification: "No mandatory email" means only that email is optional. Duplicate checking is mandatory and must never depend on an email address being supplied. ES-021's duplicate checks remain mandatory; any interpretation that they are optional is obsolete and not relevant.

- Run duplicate detection on draft submission, before each approval stage and atomically at final canonical creation/activation or approved change application. Recheck imports, map capture, offline synchronization, API submissions and concurrent requests.
- Search the company's active/inactive masters, relevant pending master requests and linked prospect/customer/supplier identities. Respect company isolation and govern disclosure of matches outside a sales user's personal territory.
- Combine normalized establishment/legal/trading names, similar-sounding/phonetic names, spelling variants, abbreviations/transliteration where supported, contact person and normalized phone/mobile, structured address/locality/postcode, independently held site location and permitted provider identifiers. Use registration/tax/business identifiers when applicable and authorized.
- Separate strong identity matches from possible fuzzy matches. Show the matched fields, similarity reasons and data quality; similarity scores alone are not proof that two businesses are the same.
- Distinguish legitimate branches, related companies, shared switchboards and reused contact numbers from true duplicate establishments. A common phone or GST identifier alone must not automatically merge distinct authorized sites.
- A confirmed duplicate must be linked to the existing canonical record rather than activated as a new one. An unresolved high-confidence collision blocks final activation. Any allowed exception requires recorded evidence and both approval stages; immutable business-key constraints still apply.
- Duplicate rules and thresholds are centrally governed and audited. A salesperson cannot bypass them by changing spelling, omitting email, using another channel or requesting a different approver.

### ES-027 - Master Data Governance: request and two-stage approval

Add a Master Data Approval / Governance workspace linked to Master Data and Process-wise Approvals. Default the governed create/change flow to Requester -> Approver 1 -> Approver 2 -> Approved canonical master/approved revision.

Scope includes user-submitted customer/prospect-to-customer, supplier, product/service and location/supporting-master creation or material changes as defined by the entity approval matrix. Governed prospect capture can first create a restricted CRM draft/request, not an automatically approved trading master. Existing supplier onboarding and protected Finance/Admin processes retain their required independent stages; define an explicit mapping instead of silently replacing stronger controls with this generic workflow.

Required lifecycle and behaviour:

1. Requester prepares a draft with establishment/entity details, contact person/phone, address/site, source evidence and relevant commercial attributes. Email remains optional where it is not a genuine process requirement. Save the request and supporting CRM work without exposing an unapproved master for trading.
2. On submission, validate required fields and run company-scoped duplicate detection. Record the submitted payload/version and route it to the configured Approver 1.
3. Approver 1 sees the proposed record and a side-by-side list of potential duplicates, including similar-sounding names, existing contact people and phone/contact details, structured address/site and relevant authorized identity fields. Show pending requests as well as existing masters, with clear match reasons and branch/relationship context.
4. Approver 1 can approve, reject, return for correction, or resolve the request by linking to an existing master. Record the decision, duplicate disposition, evidence and comments. Corrections produce a revised submission, not an invisible edit of the reviewed version.
5. After first approval, Approver 2 receives the same submitted record/version, the first approver's decision and the duplicate evidence already reviewed. Refresh the duplicate search and display any new/changed matches alongside that preserved evidence, so the second approver sees both the original comparison and the current risk.
6. Approver 2 independently approves, rejects or returns the request. Only final approval can create/activate the governed master or apply a governed change, after a final concurrency-safe duplicate/identity check.
7. Requester, Approver 1 and Approver 2 must be different people. Role substitution/delegation must preserve independence, limits and audit; do not auto-approve because a required approver is missing or on leave.
8. A material change after first approval invalidates the first decision and requires reapproval of the changed version. Do not allow Approver 2 to approve a different payload without restarting the necessary checks.
9. Keep submitted/approved/rejected/superseded versions, duplicate-match snapshots, current comparison results, decisions, identities and timestamps in an append-only audit history. Avoid retaining external-provider content beyond its permitted licence duration; use permitted references and independently collected master data in the evidence.
10. Pending/rejected requests must not be used for unrestricted quotations/orders, procurement commitments, public catalogue publication, stock postings or payments. Apply entity-specific activation gates and show clear pending status to the requester.
11. Prevent duplicate canonical creation if two requests receive approval at the same time. If another request activates first, stop/recheck/link the later one with a visible conflict rather than silently producing another master.
12. Existing approved records remain usable while a proposed change is pending, except where an authorized risk block is explicitly applied. Never retroactively rewrite historical orders, invoices, ledger references or approved snapshots to match a changed master.

Approval policy and integration:

- Configure entity/company/territory/department responsibility, approver roles, SLA/escalation, delegation, required evidence, duplicate thresholds and create-versus-change rules centrally.
- Provide requester status/history, Approver 1 queue, Approver 2 queue, overdue/returned/duplicate-resolution queues and master-data quality reporting. Reuse shared tables, review modals, comparison components and source-document links.
- Do not use an unreviewed provisional master as an automatic shortcut around two-stage approval. Define controlled draft records and stable request references until canonical approval.
- Imports and migrations must enter the governed staging/review path for masters subject to this policy. Existing Step 20 import behaviour, which can commit valid masters directly before opening cutover, is superseded as the future target for these governed entities. Opening-balance reconciliation/approval remains a separate control and does not implicitly approve every customer/supplier/product identity.
- Approved legacy/demo data and any trusted bulk-loading exception require an explicit audited policy, authorized approval and clear dataset/company scope; default automation must not grant a blanket exemption.
- Provide controlled link/merge resolution with impact review for existing duplicates. Preserve historical transactional references and audit; do not delete or automatically combine unrelated entities based on a fuzzy name match.

### ES-028 - External SRM and Logistics portals on dedicated subdomains

Provide distinct external portal entry points while retaining internal SRM, Purchasing and Logistics workspaces under the internal enterprise application.

Illustrative hostnames (replace with the organization's owned domain during deployment):

| Hostname | Audience and permitted scope |
| --- | --- |
| erp.<company-domain> | Internal enterprise users, including SRM/Purchasing, Warehouse, Logistics, Finance and governance reviewers |
| suppliers.<company-domain> | Public supplier registration/onboarding intake and authenticated supplier SRM collaboration: assigned RFQs, own quotations, POs, acknowledgements, ASN, own invoices and permitted settlement/status information |
| logistics.<company-domain> | Authenticated external transporters/3PLs and authorized drivers: assigned runs/shipments, acknowledgements, tracking events, POD, returns/COD evidence and permitted freight submissions/status |

- Host separation is a distinct branding/navigation and deployment boundary, not a second supplier, stock, order or payment database. All portals use the canonical shared API/services and source transactions.
- A supplier login sees only its approved supplier identity and authorized documents; a transporter sees only its organization/assignments; a driver sees assigned operational work. Internal cross-supplier comparisons, supplier selection, margins, customer credit, unrelated contacts and Finance/bank administration remain inaccessible.
- Public supplier registration remains explicitly separated from authenticated supplier transaction access. Do not make RFQs, POs, delivery details or POD public merely because a portal uses a public subdomain.
- Define external transporter organization/account onboarding, supplier/transporter user sponsorship, account linking, invitation or approved registration, activation/revocation, access review and scoped delegated driver access. An email or a subdomain alone must not establish a business identity.
- Use server-enforced role, company, supplier/transporter and assignment scope on every read/write/export/file endpoint, independent of hostname and hidden menus. Test direct URL/API attempts against other organizations and roles.
- Configure DNS, TLS certificates, reverse-proxy/app routing, owned-domain redirects, allowed origins and CSRF protection, and portal-specific authentication/session handling. Use host-scoped cookies by default; any single-sign-on arrangement must be explicit and must not automatically grant internal ERP access.
- Keep credentials/secrets server-controlled, maintain appropriate session/token audience and upload/download checks, and apply rate limits to public intake and external authentication. External files and evidence inherit source-document permissions.
- Retain existing standalone supplier and driver/mobile workflows. A portal web hostname is not a replacement for mobile route execution; both use the same scoped API and operational history.
- Use environment-specific subdomains for staging/production and a documented local-development equivalent. Domain purchase, production publication, DNS changes and external-account invitations require their own authorized deployment/configuration step; this scope append does not perform them.
- The public customer storefront can retain its separately configured entry point; external supplier/transporter separation does not expose internal CRM/master governance to customers or suppliers.

### ES-029 - Acceptance and implementation dependencies

- Demonstrate a 300-unique-account/30-day coverage plan with its actual available working-day count and feasible daily load. Show distance-first and time-first alternatives for an example ten-stop day with kilometres, traffic-aware travel time, visits/wait/break time and finish time. Report infeasible coverage instead of silently dropping accounts.
- Submit two similarly named establishments without email. Both approval stages must see the candidate duplicates with contact details/address and match reasons. Show a legitimate-branch exception and a confirmed-duplicate link resolution.
- Demonstrate a changed submission after first approval, a new duplicate appearing before second approval, two concurrent final approvals, a returned/rejected request and a missing/delegated approver. None may bypass the required independent review or create an uncontrolled duplicate.
- A newly captured prospect can remain a trackable CRM draft/request while its governed trading master awaits approval. After final approval, downstream documents use the canonical identity and retain the source request/audit link.
- Supplier and transporter/driver accounts can sign into their dedicated external portal hosts and perform only their assigned workflows. They cannot access internal ERP data or another supplier/transporter's records through either the portal or direct API requests.
- Extend demo data and automated browser/API tests for phonetic/address/contact matches, branch identity, two-stage approvals, working-day coverage, comparable route metrics, hostname/session separation and external identity isolation.
- Implement the governance/entity approval matrix and governed draft references before enabling automatic activation of map-captured/imported masters. Implement external identity/assignment controls before exposing the new portals publicly.

Technical feasibility reference for route cost objectives: Google Route Optimization supports distance, travel-hour and overall-route-hour cost components. Application-level objective selection and comparable-plan reporting remain NexaHORECA implementation work: https://developers.google.com/maps/documentation/route-optimization/reference/rest/v1/ShipmentModel

Scope boundary: this entry appends approved target behaviour and supersession statements only. Mandatory duplicate checks, two-stage master-data governance, route alternatives and external subdomain separation must be implemented and accepted before being described as delivered.
