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

## ES-030 — Reverse Auction Foundation and revised milestone sequencing (24 November 2026)

The user has deferred Step 22 Deployment & Production Operations, Step 23 Go-Live and the earlier Step 24 Later Enhancements. That earlier Step 24 label is obsolete for the current implementation sequence; its enhancement scope remains deferred rather than deleted. Step 24 now refers to Reverse Auction Module — Auction Foundation & Configuration. This entry supersedes the numbering only and leaves the original development milestone document unchanged.

Reverse auctions belong under Supply Chain → SRM & Sourcing and reuse approved requisitions/RFQs, canonical product/UOM/warehouse/payment masters, the common approval engine, notifications, audit controls and existing PO processing. Foundation covers configuration, source-linked items/lots, fixed INR commercial terms, timezone-aware scheduling, reduction/participation/tie/extension rules, independent approval, frozen published snapshots, controlled revisions and cancellation. Its exit criterion is buyer configuration followed by independent approval before publication.

Supplier qualification/invitations, live bidding, evaluation/award-to-PO integration and auction dashboards/UAT remain the subsequent four auction milestones. Foundation publication alone must not be described as enabling supplier bidding. No deployment, public subdomain publication, external supplier invitation or go-live is authorized by this implementation step. The implementation and verification guide is docs/STEP-24-REVERSE-AUCTION-FOUNDATION.md.

## ES-031 — Reverse Auction Supplier Qualification & Invitations (25 November 2026)

Step 25 extends the approved auction foundation with canonical supplier selection, designated-contact portal invitations, technical qualification, explicit product-category-to-supplier-capability coverage, revision-bound terms acceptance, participation confirmation/decline, common pre-bid clarifications and durable invitation/reminder notices. This entry supersedes the ES-030 statement that supplier qualification/invitations are future work; live bidding and subsequent auction milestones remain deferred to their own steps.

Qualification and invitation activity must occur after publication and before the opening instant. Active/approved Supplier Master status, completed onboarding, current enrollment and verified compliance evidence, certificate expiry, supplied category coverage and contact access are checked on the server. Shared attachments use Document Management and the same invited-contact authorization. An approved publication freezes attachment changes; material changes use a controlled revision, fresh approval, new invitations and new acceptance.

A supplier can access only invitations addressed to their active linked bidder login. Unanswered private questions remain private; published common clarifications are available consistently to eligible invited participants without exposing competitor identities or private technical evidence. Technical decision changes reset confirmation and terms acceptance. Withdrawn invitations and superseded revisions retain audit history but cannot authorize bidding or current attachment downloads. The future bid service must recheck these controls inside its serialized transaction and count distinct eligible suppliers for minimum participation.

Buyer participant tables use the shared table/create-button/modal behaviour; reference fields use the shared single-input search control. Supplier invitations and notifications are available in the existing local supplier portal at /supplier/auctions. One deduplicated participation reminder is queued within 24 hours of opening. Existing SMTP/Resend configuration and notification outbox are reused. External subdomain deployment, Step 22 operations, Step 23 go-live and the earlier later-enhancement scope remain deferred.

## ES-032 — Product Catalogue and E-Commerce Field-Master Delta (25 November 2026)

Status: Approved backlog documentation; implementation is deferred until the remaining Reverse Auction steps, including evaluation/award integration and auction dashboards/testing, are completed. This entry does not start product/catalogue development or change the hold on deployment and go-live.

Authority: User requested that the gaps identified against the supplied "Complete E-Commerce Product Field Master" be recorded only where not already covered by extended scope, and addressed after Reverse Auctions. The supplied document's AUGMIS/marketplace examples are reference material; this entry applies to NexaHORECA in this project.

This is an additive delta. No previous entry is deleted, edited or superseded. Existing completed features and previously recorded future requirements are not being reclassified as new development. Marketplace and non-physical commercial models below are recorded as conditional later capabilities, not enabled by this documentation.

### ES-032.1 — Existing scope to reuse, not duplicate

| Already covered | Existing reference / implementation boundary |
| --- | --- |
| Canonical catalogue, stock/non-stock/service classification, internal approval versus public publication, high-level product families/variants | ES-005; structured variant/attribute details absent from that entry are added below |
| Warehouse replenishment defaults/overrides, reorder thresholds, order-up-to targets, purchase pack rounding/MOQ, supplier lead time, net PR/PO/inbound coverage and automatic approved-process requisitions | ES-003; do not introduce a second replenishment engine |
| Non-catalogue goods/services and service acceptance | ES-004 |
| Storage dimensions/capacity and SKU/location drill-through | ES-009; shipping and parcel semantics below extend, rather than replace, these measurements |
| Incoming/outgoing stock views, linked supply/demand and order progress | ES-006 and ES-008 |
| Catalogue eligibility, hide/unavailable/backorder policies, split fulfilment and server checkout checks | ES-012; preorder is a distinct new capability below |
| Shared forms/tables/tabs/modals, autocomplete, API contracts, reporting and migration principles | ES-013 |
| Duplicate checking, independent two-stage master create/change approval, reviewed revisions and governed imports | ES-026 and ES-027; catalogue publication controls below reuse this governance |
| Existing prices/customer agreements, percentage promotions/slabs, UOM/tax, inventory ledgers, document versioning/expiry, RMA/refund/credit and audit/import provenance | Reuse the current domain services; their existence does not imply that every product-specific field or policy below is implemented |

The current sample catalogue represents size/material alternatives as separate canonical sellable products. Family, size and material text in descriptions/demo metadata is not a structured variant model. Existing IDs, stock, prices and transaction references must survive the future transition.

### ES-032.2 — Product identity, classification and descriptive content (specification A-C)

Add the missing structured identity and merchandising fields:

- Brand and manufacturer references, manufacturer part number, model number and business/model revision. Keep business/model revision distinct from the optimistic-lock version counter.
- Barcode and standard identifier records (GTIN/EAN/UPC/ISBN as applicable), including identifier type, validation, uniqueness policy and scan lookup. Product/SKU codes retain their existing canonical meaning and company uniqueness; an external identifier is not a replacement for the internal ID.
- Product-specific URL slug and stable public product route. Storefront slug and product slug are separate concepts; apply appropriate company/store/channel uniqueness rules.
- Structured product family/category hierarchy presentation, curated collections, tags, industry, customer segment (B2B/B2C/both) and country of origin. Do not duplicate the existing category master or infer these values only from names/descriptions.
- Short description, full description, key features, technical specifications, benefits, package contents, usage instructions, care/storage instructions, safety instructions, ingredients/materials, product FAQs and product-specific terms. Support appropriate content validation, safe rendering and controlled translations if localization is subsequently selected.
- Define mandatory and conditional rules by product type, category and publication channel. Require an approved category and complete sellable identity before publication; do not silently invalidate or publish existing legacy records when tightening rules.

### ES-032.3 — Category attributes and formal product variants (specification D)

Extend ES-005's family/variant requirement with a Category Attribute Master and governed values:

- Attribute definitions by category with data type, unit, allowed values, required/optional rule, validation range, display/search order, variant-defining flag and inheritance/override rules. Examples include size, capacity, dimensions, colour, material, thickness and pack configuration.
- Parent/family-to-sellable-SKU relationships, variant attribute values and uniqueness of valid combinations. Prevent accidental duplicate combinations or invalid mixes of category attributes.
- Variant-specific identifiers/barcodes, images, weight, cost, prices, active/discontinued/preorder state, display order and default selection. Reuse canonical SKU pricing, UOM and stock references instead of introducing another stock or price ledger.
- Category-aware product/variant editing and storefront selectors; filters/search must operate on structured attributes. Family-level availability and price summaries must be derived from eligible variants.
- Preserve current independent SKU IDs when grouping existing products. Use reviewed migration/mapping and duplicate checks; never recreate historic order, invoice, inventory or procurement lines merely to introduce a parent product.

### ES-032.4 — Additional pricing and order constraints (specification E)

Extend the existing shared pricing service with the missing commercial concepts:

- Explicit MRP/reference retail price, kept distinct from negotiated or price-list selling prices; document applicable validation and display rules.
- Fixed-amount as well as percentage discount definitions, with scope, currency/UOM basis, priority, stacking/exclusivity, effective dates, rounding, margin checks and approvals. Do not bypass the common pricing engine through storefront-only calculations.
- Product/variant-level minimum and maximum sales order quantities and ordering multiples, with clear UOM and channel/customer applicability. These are distinct from the existing minimum basket value, supplier quotation MOQ and ES-003 purchase replenishment MOQ.
- Configurable tax-inclusive input/display behaviour while preserving one consistent net/tax/gross calculation and auditable transaction snapshots. Preserve the current tax-exclusive interpretation of existing prices during migration.
- Refundable/returnable deposits, deposit eligibility and amounts, return/forfeit/refund rules, tax/accounting classification and links to Finance. Avoid treating a refundable liability as ordinary product revenue.
- Record the single-company-currency constraint explicitly. If multi-currency selling is enabled later, define supported currencies, exchange-rate source/date, conversion/rounding and Finance reconciliation before allowing offers in another currency. Existing price-list currency fields alone do not provide FX support.

Subscription pricing and billing intervals belong to the conditional subscription capability in ES-032.12, not an unused standalone field on physical products.

### ES-032.5 — Additional stock traceability and availability controls (specification F)

Reuse the stock/non-stock classification, replenishment and backorder scope already referenced above. Add only these missing controls:

- Batch/lot and serial tracking policies with mandatory identifiers at applicable receipts, transfers, allocation, pick/dispatch, returns, adjustments and counts. Retain warehouse/bin and source-document lineage for every movement.
- Manufacturing date, expiry/best-before date where applicable, lot-level available/hold/recalled/expired restrictions, expiry alerts and configurable allocation/FEFO rules. Product-level dates must not substitute for dates of individual stock lots.
- A controlled migration/opening allocation for existing balances when lot/serial tracking becomes mandatory, with quantity/value reconciliation and no invented historical traceability.
- Preorder eligibility, release/availability date, quantity limits, promised-date policy, payment/credit treatment and customer disclosures. Distinguish an upcoming release from an ordinary backorder and from physical stock already received.
- Discontinued/end-of-sale state and handling of remaining stock, open orders, replacements and alternative products.
- A hard maximum-stock constraint where needed, distinct from ES-003's replenishment target, with overrides/exceptions governed explicitly.
- A consistent per-SKU/location incoming-quantity projection derived from existing PO/ASN/transfer sources, remaining accepted/receivable quantities, cancellations and dates. Reuse ES-008 sources and ES-003 net coverage; projected incoming stock must never inflate physical on-hand.

### ES-032.6 — Rich media and product documentation (specification G)

- Explicit primary image, gallery ordering, thumbnails/renditions and editable per-media alt text. The current product-name fallback for image alt text is not a complete media metadata editor.
- Parent/variant media inheritance and overrides without copying uncontrolled files or losing source/version references.
- Product video and 360-degree media presentation, including supported formats, access, upload limits and safe delivery. These require actual viewer behaviour, not only a file URL field.
- Product-specific document purposes and presentation: manual, technical specification, warranty document, certification, installation guide and safety data sheet. Reuse the controlled document service, categories, permissions, versioning and expiry management.
- Define what may be published publicly versus available only to customers/internal users. Restrict/archive/revise media through controlled actions and preserve transaction evidence.

### ES-032.7 — Product shipping and fulfilment rules (specification H)

Extend ES-009's dimension/packing data and the existing Logistics service with:

- Requires-shipping flag; fulfilment method/owner; product and packaged shipping weight; weight/dimension units; package length/width/height and package count. Distinguish base-item, sales pack, purchase carton and final shipment measurements.
- Derived volumetric weight using the applicable carrier/service divisor and the correct packaging configuration. Packing actuals must remain distinct from master estimates.
- Shipping class, fragile, hazardous and temperature-controlled handling; dispatch/processing lead time; allowed delivery regions and shipping restrictions.
- Product/channel eligibility for free shipping, local pickup, COD and installation. Reuse company delivery thresholds and current Logistics/Finance controls rather than overwriting them with isolated product flags.
- Enforce restrictions during quote/cart/checkout, allocation, packing and dispatch where applicable; show customers the resulting availability/fulfilment conditions before confirmation.
- Third-party fulfilment must reference the existing transporter/3PL and authoritative stock/dispatch records; seller-owned fulfilment is conditional on ES-032.13.

### ES-032.8 — Product return, warranty and after-sales policies (specification I)

Extend the existing Customer Service/RMA chain with configurable product/variant policies:

- Return eligibility, return window and its date basis, permitted conditions/reasons, exchange eligibility, cancellation eligibility and status-dependent limits.
- Warranty availability, duration/unit, provider (manufacturer/company/seller where applicable), coverage/exclusions, claim evidence and applicable terms/version.
- Installation/support/repair availability, spare-parts relationships and support contact/service reference. A service booking, replacement order, refund or credit remains linked to its existing authoritative workflow.
- Preserve the policy applicable at sale; define authorized exceptions and approval reasons. Later master-policy changes must not silently rewrite the customer's original entitlement.
- Enforce these policies in customer intake and internal case/RMA handling, while retaining a governed complaint/exception path rather than simply blocking a customer from reporting a problem.

### ES-032.9 — Product SEO, search and public discovery (specification J)

- SEO title, meta description, product search metadata/keywords, search synonyms and editable image alt text, integrated with the new public product route and structured attributes.
- Canonical URL, index/noindex controls and old-to-new URL redirects, including slug changes, delisting and duplicate variant/family URL policy.
- Structured product/offer/availability data derived only from current authorized published content. Do not expose confidential customer-specific B2B prices, internal quantities or unpublished product details in public metadata.
- Consistent browser/mobile/storefront search and filters, with normalized keyword/synonym matching and category-aware facets. Free-text descriptions alone do not satisfy attribute search.

### ES-032.10 — Merchandising, relationships and publication (specification K)

- Featured, bestseller, new-arrival and recommended product presentation, badges and display priority. Define whether a label is manually curated or transaction-derived, its validity and its permission/audit requirements.
- Related, complementary, upsell, cross-sell and frequently-bought-together relationships. Prevent invalid/self/cyclic references where relevant and respect active/publication/stock eligibility.
- Curated campaign assignments and channel-specific product publications (website/mobile/B2B as configured), with launch/unpublish schedules, explicit timezone and retry-safe jobs. Reuse existing promotions and effective dates rather than duplicate discount rules.
- Product ratings/reviews, with customer/order linkage where required, moderation/publication rules, abuse controls, aggregate rating derivation and access/privacy handling. This is missing from the current implementation and was listed in the supplied recommended table structure.
- Bundle membership links into ES-032.12's bundle rules; a marketing relationship alone must not create stock or change order pricing.

### ES-032.11 — Product regulatory data, safety and recalls (specification M)

Extend current tax classification and controlled certificates/documents with:

- Structured country of origin, regulatory category, certification identifiers/issuer/validity, manufacturing licence and food/drug licence references where relevant to the product type/category.
- Import/export/geographic restrictions, age restrictions, hazardous-goods classification, traceability requirement and legal disclaimers. Applicable mandatory fields and validation must follow approved jurisdiction/category rules rather than require irrelevant fields for every product.
- Safety data sheet and related evidence linked through ES-032.6's controlled document purposes; expiry/version management remains in the common document service.
- Product recall status, reason, affected SKU/lots/serials and dates, supporting evidence and authorized release/closure. Link recalls to receiving blocks, holds, reservation/dispatch restrictions, delivered-customer traceability, notifications and the existing returns/service process.
- Publication and trading gates for required expired/missing compliance evidence, with explicit exception authority and audit. A stored PDF alone must not imply verified compliance or automatic eligibility.

### ES-032.12 — Conditional additional product/commercial models (specification N)

Record these separately in the post-auction backlog. Define their business applicability and acceptance before implementation; physical-product checkout must not be assumed to support them merely because a product-type value can be selected.

| Capability | Additional delta beyond existing scope |
| --- | --- |
| Digital products | Controlled download/delivery entitlement, licence-key policy, download and activation limits, access expiry, versioning, revocation and refund effects |
| Software | Platform/OS compatibility, supported versions, seats, licensing model and entitlement/activation linkage |
| Customer-facing services | Duration, service location, provider, delivery method, appointment/capacity scheduling and booking/rescheduling/cancellation; reuse ES-004 service acceptance and ES-012's no-fictitious-stock principle |
| Subscriptions | Recurring price/currency, billing interval, renewal/cancellation policy, trial period, setup fee, customer consent, invoice/payment scheduling, failed-renewal handling and Finance reconciliation |
| Bundles/kits | Included canonical SKUs/quantities, fixed/dynamic pricing rule, component availability, reservation/pick/return allocation and stock-versus-virtual-kit accounting rules; prevent double stock/revenue counting |
| Custom/made-to-order | Structured configurable options, customization instructions, production lead time, artwork/proof revisions and customer approval before production/dispatch; retain links to the existing packaging enquiry, quotation and canonical Sales Order |

### ES-032.13 — Conditional multi-seller marketplace (specification L)

The current approved Supplier Master and supplier procurement portal do not constitute a marketplace seller/offer system. Record the following as a distinct later commercial capability if NexaHORECA adopts multi-merchant selling:

- Explicit global-versus-company catalogue ownership and access rules, approved seller identity, seller product reference/SKU and canonical product/variant-to-seller-offer relationship. No merchant may overwrite another merchant's protected data.
- Seller price/currency, inventory/fulfilment source, dispatch lead time, return policy and warranty terms, with offer status, approval, suspension, effective dates and customer disclosures.
- Commission plans and calculations, secure settlement account references, seller payable/settlement reconciliation, refunds/chargebacks and payout approval. Reuse Finance controls; banking credentials must not be copied onto public product/offer records.
- Seller-specific stock ownership, fulfilment and availability without a duplicate uncontrolled inventory ledger; define multi-seller cart/order splitting, taxes, fulfilment, cancellations, returns and customer-service responsibility before enabling checkout.
- Catalogue -> SKU/variant -> seller-offer separation only where this business model is selected. Preserve current company-scoped canonical product IDs and do not create a separate storefront product database.

### ES-032.14 — Product editor, publication lifecycle and data provenance (specification O and recommended screen)

Reuse ES-027's master-data approvals and existing audit/import provenance. Add the missing product-specific presentation and publication controls:

- A category/type-aware product workspace with Basic Information, Variants/Attributes, Pricing, Inventory, Media, Shipping, SEO/Marketing, Compliance and Audit tabs; show applicable sections and completeness errors without one oversized flat form. Reuse shared components and table/action/modal behaviour already required by ES-013.
- Product-field edit/view permissions for sensitive costs, commercial terms, compliance and publication, enforced by FastAPI as well as the UI. Dependent references and attribute requirements must be validated consistently across browser, mobile and imports.
- Explicit draft/submitted/approved/rejected product revision presentation integrated with ES-027, and a distinct channel publication lifecycle with published/unpublished/scheduled/archived timestamps, actor and reason. Master approval does not itself publish to all channels.
- Expose creator/editor, submitter/approvers and decisions, creation/update/publication/archive timestamps, data version and meaningful field-level history through the shared audit/governance sources. Do not introduce an unrelated second approval or audit engine.
- Preserve import batch/source/external ID references already available in migration links. Add an ongoing external ERP reference/mapping and synchronization contract only when selected: source ownership, idempotency, change/conflict handling, error queues and reconciliation. An import source key alone is not a bidirectional ERP integration.

### ES-032.15 — Post-auction implementation boundary and acceptance

After Reverse Auctions are completed, plan this delta together with its existing ES-003/005/009/012/013/027 dependencies in reviewable increments. Establish the exact field dictionary, relationships, mandatory/conditional rules, permissions and backfill strategy before changing the schema or forms. Conditional marketplace, digital/software, service-selling and subscription capabilities remain separately identifiable backlog items, not prerequisites for a physical HORECA catalogue improvement.

Minimum acceptance for the applicable increments:

1. Group existing cup/box size and material SKUs into a governed family without changing their IDs, historical references, stock totals, prices or financial values. Select/search actual variant attributes in browser/mobile/storefront, with no duplicate valid combinations.
2. Demonstrate draft/review/approved product handling and independent scheduled publication. Incomplete/unapproved/ineligible products cannot be published or ordered by bypassing the UI or importing another payload.
3. Reconcile MRP/negotiated prices, quantity constraints, fixed/percentage discounts, inclusive/exclusive tax and deposits through the same pricing/Finance services. Preserve existing price meaning and approved transaction snapshots.
4. Trace a lot/serial through receiving, stock movement, dispatch and return; expire/recall it and block affected stock appropriately. Reconcile migrated opening quantities/value and retain a documented limit on pre-existing traceability.
5. Enforce applicable shipping, preorder, return and warranty policies, retaining the policy version agreed at sale and governed exception handling. Verify shared media/document access and publication restrictions.
6. Verify public product routes, redirects, metadata, structured data, search/filter behaviour, merchandising and review moderation without leaking internal or customer-specific information.
7. Extend realistic India sample data, import validation, API/component/browser/mobile tests and role/concurrency/workflow tests for the selected increments. Conditional commercial models need their own complete transaction and reconciliation acceptance, not merely new product fields.

Scope boundary: this entry documents the uncovered field-master delta only. Existing replenishment, backorder, governance, shared UI and domain integration requirements remain owned by their earlier entries. No new product feature, migration, database change, deployment or implementation milestone is marked completed by this append.

## ES-033 — Reverse Auction Live Bidding & Controls (25 November 2026)

Step 26 implements live supplier bidding, the internal buyer console, database-clock opening/closing, immutable accepted offers and durable accepted/rejected acknowledgements. This entry supersedes ES-030/ES-031 statements only insofar as they defer live bidding; evaluation/award-to-PO integration and auction analytics/UAT remain later auction steps. ES-032 product/catalogue delta remains deferred until the Reverse Auction steps are completed. Deployment and go-live remain on hold.

Newly saved configurations explicitly publish all-lot coverage, reduction against the supplier's own previous lot amount (starting amount for the first bid), and technical pause/resume preserving remaining duration. These rules are included in independent approval and revision-bound supplier acceptance. Legacy publications lacking them remain blocked until a controlled revision, fresh independent approval and fresh invitations/acceptance; they are not silently enabled.

Bids are net delivered INR lot totals excluding GST on fixed approved terms. Require all lots exactly once, positive amounts at paise precision, the published absolute/percentage reduction and a fresh room sequence. Rank the latest eligible full-basket offer per canonical supplier, with first server-accepted sequence breaking ties. Suppliers receive only their own amounts/history/rank and server status; buyer-only identities, competitor prices and offers remain protected by backend authorization.

Company serialization covers concurrent bid admission, state/control changes and closure. PostgreSQL server time is checked after locking and after validation, so waiting in a queue before the deadline cannot authorize a late bid. Exact UUID/body retries return the original immutable acknowledgement and acceptance timestamp; changed bodies conflict. Browser recovery preserves an uncertain submission across reload, explicitly retries that identity and disables new bids when offline or when the room/rank is stale. Offline bids and automatic repricing/resubmission are not introduced.

At opening, require the published minimum number of distinct currently invited, technically qualified, confirmed, terms-accepted eligible suppliers. Insufficient participation closes the round; later eligibility loss pauses it. Closing also requires accepted offers from the minimum distinct eligible suppliers to record normal completion. Insufficient rounds may obtain a new controlled approved revision while preserving all earlier accepted bids. Rank/closure never constitutes an award or creates a PO/payment.

Any accepted bid within the extension window adds the published duration to the current effective closing deadline, up to the maximum extension count. Replays/rejections never extend it. Authorized technical pause/resume/cancellation require a reason and current version/sequence, retain accepted history and notify participants. Resume cannot exceed the approved delivery date including remaining extension budget. Clients and the dedicated clock worker reconcile to server time after disconnection/restart; no browser needs to remain open for closure, and a recovered server cannot retrospectively accept late bids or invent an extension.

Implementation guide and evidence: docs/STEP-26-REVERSE-AUCTION-LIVE-BIDDING.md. Shared components, supplier qualification, controlled documents, company isolation, audit and notification outbox remain canonical. Browser/mobile contracts are shared; the delivered room is responsive web. Real concurrency, duplicate/rejected acknowledgements, deadline/extension boundaries, worker closure, insufficient participation, immutable history, legacy revisions and reconnection are acceptance requirements; physical-device/business-user sign-off remains distinct from automated evidence.

## ES-034 — Reverse Auction Review: Remaining Business Rules, Data Relationships and Acceptance (25 November 2026)

Status: Reviewed scope delta only; no application, database or auction rules are changed by this entry. Incorporate applicable gaps into the remaining Step 27 Evaluation/Approval/PO and Step 28 Dashboards/Testing/UAT work. Completed Steps 24–26 are not being rebuilt or declared incomplete wholesale. Deployment/go-live remain on hold and ES-032 remains deferred until the auction steps are completed.

Source: User-supplied "Reverse Auction Module — Scope Review & Recommended Database Tables", reviewed against the current auction models, configuration schemas, bidding services, screens and ES-030/031/033. The attachment describes Step 26 as future work; that status is obsolete because Step 26 is now implemented. Its suggested 21 tables are a logical reference, not an instruction to create 21 new tables or rename the existing schema. Its external procurement-guidance references are not independently verified by this documentation review and are not asserted as legal/compliance certification.

### ES-034.1 — Already covered; retain the existing services

- Approved PR/RFQ linkage, frozen source/specification/rule snapshots, independent publication approval, controlled revisions and fresh revision-bound supplier acceptance: ES-030/031 and the existing auction service.
- Server-side designated-contact, supplier/onboarding/category/document eligibility; distinct-supplier participation counting; own-bid/rank confidentiality and source-controlled attachments: ES-031/033.
- Atomic serialized admission, durable accepted/rejected acknowledgements, exact retry recovery, immutable accepted bids, decimal money, effective deadlines, extensions, technical pause/resume/cancel and insufficient-participation outcomes: ES-033. These are not new missing features.
- Current published baseline: INR, net delivered lot totals including freight/other charges and excluding GST; fixed payment terms; all lots required in every submission; latest eligible full-basket total determines provisional rank; first accepted sequence breaks equal totals. Each lot must improve the supplier's own previous lot amount, or starting amount on its first submission, by the configured decrement. Any accepted bid inside the window extends the current deadline up to the published maximum; rejections/retries do not.
- Current deadline is exclusive and checked using database time after locking and validation. Merely reaching the network before closing does not reserve eligibility while queued. Preserve this documented admission policy; any different receipt-time policy requires explicit publication, implementation and boundary tests.
- Rank/normal closure never authorizes an award, PO or payment. Reuse the common approvals, supplier/product/document masters, notices, audit and standard PO service; do not add parallel purchasing or approval engines.

### ES-034.2 — Bidding modes, lot allocation and published award policy

The present implementation supports individual products or grouped source lines within lots, but requires a complete all-lots basket and ranks that basket. It does not provide independent per-item/per-lot bidding, separate lot clocks/ranks or split/multi-supplier awards.

- Explicitly capture and freeze bidding mode, ranking basis, lot indivisibility/splitting policy and permissible award mode before publication. Distinguish a single-item lot from an independently ranked/awardable lot. Keep current basket behaviour as a valid explicitly named mode.
- Add independent item/lot bidding and ranking where selected, with stable lot/item identities, coverage requirements, quantity/UOM rules, lot-level runtime/extension semantics and clear partial-participation rules. Do not infer these capabilities from the existence of multiple lot prices in one basket bid.
- Define whether awards must cover the full basket, may select complete lots, or may split quantities across qualified suppliers. Publish minimum/maximum allocations, split restrictions, residual-demand treatment and the tie rule for the selected award basis.
- Publish the evaluation formula and permissible award deviations/exclusions before bidding. A non-leading supplier selection requires a reason plus independent review against those pre-published rules; free text cannot authorize a noncompliant selection. Lowest bid must not automatically win.
- Existing publication freezes configuration but does not yet model the full evaluation/award policy above. New mandatory policies must use a controlled revision, approval and supplier acceptance for affected existing auctions; never retrofit them after bids are known.
- Anonymous best-price visibility/current-best decrement mode is a separate optional future capability, not enabled by this review. Keep rank-only/own-previous-price rules unless another mode is explicitly approved and published.

### ES-034.3 — Comparable costs and immutable evaluation evidence (Step 27)

- Add structured accepted bid line/lot breakdowns as needed for award and standard PO lines: source line, product/specification/UOM snapshot, approved quantity, unit price, net amount, freight, other permitted charges, tax code/rate/amount and rounding. Grouped lot totals alone cannot determine how multiple source items are priced on a PO.
- Define a published line-allocation rule or require the supplier's line breakdown at bidding; resulting line amounts must reconcile exactly to the accepted lot/basket offer. Do not invent an undisclosed unit-price allocation during award.
- Current bids already include delivered freight/other charges and exclude GST. Prevent double counting by adding freight again. For any new landed-cost mode, explicitly state included/excluded charges, GST treatment and recoverable versus nonrecoverable tax, using canonical tax/Finance rules. No post-close private cost adjustment may change the published comparison basis.
- Store versioned evaluations tied to the exact publication/rules snapshot and immutable bid IDs: evaluator/time, supplier eligibility evidence, line/lot/basket totals, published cost adjustments, evaluated totals/ranks, tie resolution, exclusions and reason. Separate live provisional rank from the frozen evaluation and formally approved award.
- Revalidate supplier approval/blocking, current required compliance and authorized terms at evaluation/award/PO creation. Preserve eligibility-at-bid evidence separately from later eligibility; current master changes must not rewrite historical accepted bids or an earlier evaluation snapshot.

### ES-034.4 — Award allocation and duplicate-safe standard PO conversion (Step 27)

- Record award recommendation/header and line allocations linked to evaluation, accepted bid, supplier, stable auction lot/item and original approved PR/RFQ line. Use independent common approval; reject self-approval and unauthorized delegation/role/company access server-side.
- Recalculate remaining approved procurement demand within the serialized allocation transaction, including prior awards, ordinary POs, cancellations and other active commitments. Prevent over-awarding across auctions and non-auction purchases; the current one-active-auction-per-PR constraint is not a substitute for quantity accounting.
- Define partial/multiple-supplier award, cancellation/reversal and residual-demand rules. Reconcile quantities, UOM conversions, net/tax/gross values, delivery and payment terms from approved source through allocation to standard PO.
- Create POs only from approved allocations through the existing procurement service. Persist unique award/allocation-to-PO references and command fingerprints; retries or concurrent requests return the same result without duplicate POs, duplicate lines or consumed quantities. Rejected/returned/pending awards create no PO.
- Preserve a traceable auction → bid → evaluation → approval → allocation → PO chain. Subsequent PO changes/cancellation must follow normal controls and explicit reconciliation of sourcing commitments; never edit immutable bids to match a changed PO.

### ES-034.5 — Supplier participation and evidence refinements

Current participation is contact/revision scoped (`auction_id`, `revision`, `contact_id`); live ranking and minimum counts already consolidate by canonical supplier. This differs from the attachment's one supplier-participant plus multiple authorized contacts model.

- Establish one canonical supplier participation/qualification decision per auction revision, with separately authorized bidder contacts. Define authority for confirming/declining, shared supplier terms acceptance, revocation and conflicting contact decisions. Preserve contact-level actor attribution and existing history during any migration; two contacts must not create two suppliers or inconsistent supplier-level qualification decisions.
- Qualification evidence currently resides in participant JSON and shared audit. Add explicit qualification review/valid-until and historical decision links where required; continue to recheck canonical document expiry and category eligibility. A stored qualification flag must not override expired mandatory compliance.
- Retain invitation, notice delivery/response and revision-acceptance evidence through the existing notice/delivery and participant records. Add reportable links for notified revision, acknowledgement timestamp, terms hash and authorized contact rather than introducing another mail engine.
- Existing retry identity is company + authenticated actor + command UUID, bound to the participant/body fingerprint. Document that another contact cannot replay that actor's command. If supplier-wide delegated recovery is added, explicitly authorize and constrain it; do not silently change retry ownership.

### ES-034.6 — Logical table mapping and targeted evidence gaps

Retain existing physical names. Normalize only where needed for constraints, querying or new business behaviour; JSON snapshots remain valid immutable evidence when properly validated and linked.

| Attachment concepts | Current counterpart / remaining delta |
| --- | --- |
| Auction header; rule versions | `sourcing_auctions`, `sourcing_auction_snapshots`; extend published configuration with ES-034.2 policies |
| Lots and lot items | Frozen configuration/source-line JSON; stable governed lot/item identities and allocation relationships are needed for independent lots and award/PO reconciliation |
| Participants and bidder contacts | `sourcing_auction_participants` is contact/revision scoped; supplier-level governance delta is ES-034.5 |
| Qualifications, invitations, revision acknowledgements | Participant evidence/acceptance JSON, snapshots, events, shared notices/audit; extend reportable evidence without duplicate engines |
| Clarifications | `sourcing_auction_questions`; existing controlled shared answers remain canonical |
| Bid attempts and accepted bids | `sourcing_auction_bid_attempts`, `sourcing_auction_bids`; existing immutable ledgers, with actor/command identity and per-bid revision/sequence |
| Bid lines | Currently per-lot amount JSON; structured item/cost/quantity attribution remains ES-034.3 |
| Lot runtime | `sourcing_auction_rounds` is auction/revision scoped; per-lot runtime is required only for the additional independent-lot mode |
| Extensions and incidents | Current round state plus `sourcing_auction_events` and audit; add structured immutable trigger-bid, old/new deadline, extension ordinal and incident start/end/reason/decision/notification links for direct reconciliation and reporting |
| Evaluations, evaluation lines, awards, award lines and PO links | Future Step 27 work with common approval and standard procurement PO records; do not claim the lifecycle enum values implement these workflows |

All added relationships require company ownership checks and appropriate foreign-key/unique/check constraints. Preserve immutable history and current server-side permission enforcement; company-scoped models alone do not imply database row-level security has been enabled. Review and test the actual isolation mechanism, including API reads/writes, export and files. Use DECIMAL/NUMERIC money, aware UTC instants and published IANA display timezones.

### ES-034.7 — Remaining UI/reporting improvements

- Supplier room: show source item quantities/UOM/specifications beside lot prices, plus the calculated maximum admissible next price per lot (first/subsequent bid and paise rounding). This is an upper bound in a reverse auction, rather than a "minimum next bid". Continue to show only own confidential data and permitted rank. Distinguish historical rank-at-acceptance, when recorded, from current recalculated rank; do not invent historical ranks.
- Buyer/auditor: per-lot starting/current accepted prices and valid bid counts, structured extension/incident history with actors/reasons/references, and clearly labelled eligibility, provisional rank and final evaluation. Current console already displays participation, basket offers/history and price movements; add only the missing breakdowns.
- Add shared evaluation, award approval and auction-to-PO registers with drill-through to source/evidence, selected versus recommended supplier, deviation review, approval state, allocation and PO status. Dashboard savings must use a declared comparable baseline; do not label starting-price reductions as realized savings automatically.

### ES-034.8 — Acceptance additions for Steps 27–28

Retain Step 26's existing concurrent bid/retry, exact deadline, extension limits, rank privacy, cancellation, pause/reconnect, insufficient participation and legacy-revision tests. Under the current fresh-sequence policy, simultaneous requests can yield one acceptance and one stale-room rejection; deterministic handling does not promise both bids will be accepted.

Add explicit end-to-end acceptance for:

1. Published basket versus independent-lot/split rules, first-bid ceilings, formula/tax/rounding and exact bid → evaluation → award → PO line/value reconciliation, including a grouped lot with different products.
2. Equal evaluated totals, allowable non-leading selection, prohibited deviations, disqualified/expired supplier, insufficient valid bidders and rejected/returned/self-approved award attempts; no unauthorized award or PO.
3. Concurrent partial awards and ordinary PO creation against the same approved PR balance, duplicate award-to-PO requests and retry after a lost response; no over-ordering or duplicate financial commitments.
4. Multiple contacts for one supplier, conflicting participation/qualification actions, contact/session revocation or expiry, secure re-login and recovery of accepted history; direct cross-supplier/company/API/file/export access denied.
5. Structured extension evidence reconciles to effective deadlines and trigger bids. Actual application/database restart or platform interruption retains accepted bids/acknowledgements and leads to an audited, notified incident decision; a simulated browser network failure alone is not full outage acceptance.
6. Representative concurrent-supplier load, polling/lock contention, deadline latency and recovery measurements with agreed acceptance thresholds. Existing correctness races are not a production capacity certification.
7. Business-user and real-device acceptance covering the complete sourcing-to-PO chain, financial reconciliation, defects/retests and explicit sign-off. Automated responsive browser evidence does not constitute physical-phone or business acceptance.

Implementation boundary: this append records shortcomings and refinements only. Detailed award/evaluation work belongs to Step 27; cross-chain reporting, robustness and business acceptance belong to Step 28. Any new pre-bid mode/formula must be configured and independently approved before the affected auction opens, even when delivered during those milestones. No additional numbered milestone, schema duplication, live-auction rule change or deployment is performed by this review.

## ES-035 — Reverse Auction Evaluation, Independent Award and Standard Purchase Order (25 November 2026)

Step 27 implements the current full-basket auction's closed comparison → immutable evaluation → independently approved award → standard draft PO chain. This entry supersedes ES-030/033/034 statements only where they describe this delivered evaluation/award/PO chain as future work. Earlier content is preserved. Independent item/lot bidding, split/multiple-supplier allocation, supplier-level participant/contact restructuring, structured interruption/extension registers, wider auction analytics/capacity/outage acceptance and formal business/physical-device UAT remain identifiable ES-034/Step 28 backlog items; this step does not mark that entire delta delivered. ES-032 remains deferred until the auction steps finish; deployment and go-live remain on hold.

The published `delivered_net_full_basket_v1` policy freezes whole-basket/single-supplier coverage, net delivered ranking excluding GST, fixed delivery/payment terms, supplier-authored item prices and included freight/other charges, product tax rates and the configured charges GST rate. An eligible leader is recommended; another eligible supplier requires recorded justification and independent review within those same published constraints. No automatic award occurs at closing. Existing publications without this policy and accepted commercial evidence cannot acquire it after bidding; controlled revision, approval, invitations, acceptance and new bids are required, preserving previous history.

Every policy-enabled bid includes exact source-item coverage, quantity/UOM references, unit prices and included lot charges that reconcile to the accepted net lot/basket totals. Comparison displays unit prices, lot totals, freight/other charges, applicable GST, gross amount and fixed delivery commitments. Included freight is not counted twice in ranking. Decimal calculations, cumulative charges-tax allocation and standard procurement value limits preserve invoice/PO reconciliation. Accepted breakdowns and evaluation snapshots are immutable; the snapshot retains the published rules, accepted offers, eligibility, leader, selected bid and justification.

Awards use the common `auction_award` approval type/source and the existing matrix/inbox, clarification, rejection, multilevel, delegation and history controls. Recommenders and auction creators/owners cannot approve their own award. Final approval revalidates supplier/category/compliance/contact eligibility, minimum competitive participation, current approved demand and existing PO/award commitments, delivery date, warehouse and payment terms. Company serialization, versions, one active award per revision, immutable command receipts and a unique award-to-PO link prevent concurrent/retried duplicate purchasing or quantity overcommitment.

Final independent award approval atomically creates the existing standard **draft** PO, its source lines and a linked standard procurement award without price/quantity re-entry. Normal PO approval remains required before supplier acknowledgement/ASN/GRN/invoice matching/payment; the award does not bypass existing procurement authorizations. PR → RFQ/source → auction revision → immutable bid → evaluation → common award approval → standard award/PO identifiers and PR line ancestry are retained. Direct-PR auctions create a traceable closed RFQ source record during conversion, without inventing an earlier supplier quotation competition. Ordinary PO creation retries against that award return the existing PO. Cancelled POs/approved allocations are not automatically reopened/reissued by this release; controlled exception handling remains necessary.

Supplier outcomes use the shared durable in-app/email outbox and disclose only their own selected/not-selected result, with no competitor offers or internal comparison/justification. Common forms/tables/modals and responsive browser/API contracts are reused. Actual email delivery requires working transport configuration and is distinct from queuing; physical-device and business sign-off remain distinct from automated evidence. Implementation, controls and verification evidence: docs/STEP-27-AUCTION-EVALUATION-AWARD-PO.md.


## ES-036 — Step 28: Auction dashboards, reports, recovery verification and UAT readiness (26 November 2026)

This entry supersedes ES-035 and earlier statements only where auction analytics, report exports and the native supplier auction screen were described as future work. It does not mark the whole ES-034 review delta or business acceptance complete. Earlier content is preserved.

The auction workspace adds upcoming/live/paused/completed counts, configuration/evaluation/award queues, supplier-versus-contact participation and bid activity, accepted sequence/time price movement and drill-through. Blank date filters cover all history; filters use opening dates in company timezone. Dashboard measures use the current revision; history/comparison/award CSV and Excel exports cover all matching revisions, require a separate export permission, are audited, and remain unavailable to supplier accounts. Comparisons come from immutable evaluation snapshots; repeated lot/basket values are labelled to prevent accidental summation.

A private, evidence-backed same-basket net-delivered INR baseline can be configured, independently approved and frozen before publication. Only approved awards generate negotiated savings against that baseline, retaining negative price movement and disclosing PO status. Starting-price reductions are separate, absent baselines are not invented, and negotiated savings are not represented as realized invoice savings. No post-bid baseline insertion or rule change is permitted. Supplier responses exclude the buyer baseline.

The native Expo supplier portal now provides invitation/specification/document review, published rules, current terms/participation, clarifications and online live bidding with own rank/history and server acknowledgements. New offline or stale bids are blocked. Uncertain online submissions are retained in app-private company/user/invitation-scoped SQLite for explicit exact-identity recovery after reconnect/relaunch; they are not automatically consumed by offline sync. Android bundle compilation does not constitute installation or physical-device acceptance.

Technical verification includes full backend regression, permissions/isolation and immutable history, financial reconciliation, concurrent commands, extensions and closing boundaries, exports, and isolated worker termination before and after commit followed by fresh-process retry/closure. A local populated dashboard query budget is measured. These checks do not certify production-scale capacity or a production database/network outage. Browser end-to-end evidence and execution status are recorded in docs/AUCTION-UAT-SIGN-OFF.md and artifacts/step28-*.

The user will perform buyer, supplier and independent-approver business UAT on Android and laptop using separate application identities. docs/STEP-28-AUCTION-DASHBOARDS-TESTING-UAT.md supplies setup/reconciliation instructions; docs/AUCTION-UAT-SIGN-OFF.md remains unsigned until actual execution and blocking-defect resolution. Physical Android/native runtime, named business acceptance and operational capacity acceptance remain pending; iPhone acceptance is not claimed. The current supported mode remains full-basket/single-supplier. Independent-lot/split awards and other undelivered ES-034 deltas remain identifiable backlog. ES-032 is separate follow-on scope; deployment and go-live remain on hold.


## ES-037 — Organisation units, positions and dated user assignments

The Users & Roles frontend-only design has been extended, with explicit user authorization, to a real company-scoped organisation hierarchy. This entry supplements earlier organisation/master-data scope and supersedes only statements that organisation units, positions and assignment history are absent. Earlier text remains unchanged.

Users & Roles now includes an Organisation tab with Company/Division/Department/Team/Branch/Warehouse units and sub-units, named positions, coloured type icons/badges, filled/vacant indicators, unit/subtree filtering and shared modal actions to add/edit units, positions and dated assignments. Position classifications include Head, Manager, Executive, Reviewer, Administrator and Staff; these classifications are not security roles. Existing company users are selected through the shared searchable input, without creating a separate person master. Company totals and unit/subtree filled counts derive from actual assignments.

Backend controls enforce company ownership, stable reference codes, edit versions, one active Head position per unit, no hierarchy cycles and one occupant per position for inclusive non-overlapping date ranges. An individual may hold multiple positions. Company-scoped idempotency receipts and serialization prevent duplicate or conflicting simultaneous assignments; a database guard also protects assignment overlap. Current, scheduled, past and cancelled history is retained. Deactivation replaces hard deletion; current/future assignments and dependent active records must be resolved first. Cancellation requires a reason and cannot be reversed into an active assignment. All changes retain audit context.

New tables are organisation_units, organisation_positions, organisation_assignments and organisation_commands under migration 20261126_organisation. Viewing uses platform.users.view and administration uses platform.users.manage, enforced by FastAPI. Position assignment never changes login, security role membership, permissions, existing approvals or business transaction authorization. No position-based approval routing, project master, payroll or automatic inheritance is added. Main-company structures/assignments are not fabricated on installation.

Implementation, operating instructions and evidence are documented in docs/ORGANISATION-POSITIONS.md and artifacts/organisation-*. The main migration is protected by encrypted backup and isolated restore verification. Browser viewport checks are technical evidence, not physical-phone or business UAT sign-off.


## ES-038 — ES-001–005 implementation and supersession clarification

This entry records the extended-scope foundation implementation without altering earlier entries. ES-015/016 remain authoritative for structure: SRM & Sourcing and Purchasing/P2P are peer functions under Supply Chain; statements in ES-002 treating all SRM as inside P2P are superseded by that refinement. Sales groups CRM, Pricing/Commercial, Sales Orders and Commerce. Finance retains its accounting ownership. Shared browser/native navigation preserves permission-filtered internal and portal access.

Approved catalogue classification, stock/non-stock/service types, procurement/sales eligibility, public publication, product families and per-SKU variant descriptions now use shared canonical masters. Existing records preserve publication choices; automatic replenishment and replenishing-site enablement backfill disabled. Product defaults and full warehouse overrides explicitly enable inclusive stock replenishment. Usable stock, firm demand, PR/PO coverage, QC exclusions, pack/MOQ/conversion precision, cancellation, delays and surplus are evaluated through canonical services. Positive uncovered need generates a traceable standard PR for independent common approval; missing routing/cost/configuration remains a visible exception. Rejected requests do not silently regenerate under the unchanged policy revision. Scheduled catch-up uses the existing Work scheduler; serialized commands and persisted commitments protect retries and concurrent evaluation.

Service coverage policies support expiry, entitlement and calendar renewal with contract/budget/purpose/scope evidence. They create ordinary independently approved procurement requests, never physical inventory. Non-stock/service PO acceptance is independently recorded and used by invoice matching rather than fictitious GRNs.

The primary manual requirement supports controlled non-catalogue goods/services with similarity suggestions, justified override, specification, cost/tax, purpose/department/budget, date and attachments. Stock-controlled requests must map to an approved canonical SKU before requisition/sourcing. Genuine non-stock specifications use the same PR/RFQ/PO/acceptance/invoice/payment lineage; catalogue emergencies retain a justified exception path. No dummy stock SKU, parallel supplier/payment ledger or automatic storefront publication is introduced. Null ad hoc lines are explicitly outside canonical-item auction sourcing.

Operating setup, migration defaults and acceptance checks are documented in docs/EXTENDED-SCOPE-001-005.md. Technical evidence uses artifacts/es01-05-*. Laptop/physical Android business acceptance remains for the user. This batch does not claim ES-010 maps, later dashboards/storage mapping, storefront backorder/hide policies or later product-field deltas. Deployment and go-live remain on hold.


## ES-039 — ES-006–010 implementation, OSM decision and verification

This append supplements ES-006–010 without editing prior scope. Operations & progress provides permission-scoped leadership/personal dashboards with source evidence/CSV, shared SO/PO lineage and separate operational, delivery and payment states, site-timezone expected/actual daily workload, and storage layout/detail with measured capacity, compatibility and inbound commitments. Warehouse actions retain existing audited services and shared forms with location context. Unknown capacity, absent exact stage timestamps and invoice-level payment allocations remain explicit rather than fabricated. Existing module lifecycle/closure rules remain authoritative.

The user selected OSM-based maps in place of the earlier Google Maps proposal for ES-010. Shared browser/native location selection supports explicit public-address search, pin placement/confirmation, structured addresses, immutable actor/time/source evidence and manual unverified fallback. Master reference locations and visit planning pins remain separate. Explicit GPS evidence is still required for verified attendance/visits/POD; denied/unavailable evidence creates a controlled unverified review path. Traffic-aware routing and nearby-business discovery are not delivered by this provider decision. Public OSM hosting is best-effort and policy-limited; Nominatim search is explicit, cached and globally rate-limited to one request/second. Higher-volume hosting/provider selection remains an operational prerequisite.

Operating instructions, supported browser/native differences, provider restrictions, technical evidence, existing Expo dependency advisories and pending laptop/physical-Android business acceptance are recorded in docs/EXTENDED-SCOPE-006-010.md. Main schema is 20261127_location_address; encrypted before/after backups and isolated restore checks passed. Automated backend/browser checks and native bundle export do not constitute physical-device or business sign-off. Deployment and go-live remain on hold.


### ES-040 - ES-011–020 implementation record and acceptance boundaries

Recorded: 2026-11-28 (Asia/Riyadh).
Authority: User instructed continuation of the next extended scope batch, with the attached ES-011–020 requirements. ES-001–010 implementation is retained.

- Process queues aggregate common approvals and link independent specialist supplier verification/Finance/matching reviews. Matrix criteria now include warehouse, risk and bounded margin. Maker-checker, stale-version rejection, clarification/reapproval, delegation/escalation, audit and permission-scoped notification controls remain authoritative.
- Storefront stock policy is configurable: hide unavailable, show unavailable without checkout, or explicitly allow backorder, with product overrides. Only active approved sellable catalogue products explicitly published to the channel qualify. Pricing/stock/credit/eligibility are rechecked by the server.
- The implemented fulfilment alternative in ES-012 is wait-for-complete at one eligible warehouse. Confirmed waiting storefront commitments reduce further promises; stock remains in the WMS ledger. Full-order allocation rechecks stock and credit. Browser cancellation and controlled dispatch-estimate changes retain audit/version controls and configured notifications. Estimates can be marked unknown; they are not guaranteed inbound/delivery dates. Split fulfilment, online payment capture and a later service-booking catalogue are not introduced here.
- SRM & Sourcing and Purchasing/P2P are peer functions under Supply Chain alongside Warehouse and Logistics; Finance retains financial authority. Approved repeat-purchase sources can supply a standard PO from an approved PR without a fresh RFQ. The current source agreement model has fixed commercial terms, dates, supplier, stock product, site and a maximum cumulative base-UOM quantity. It supports complete single-product PR call-offs; multi-product framework contracts, partial call-offs and service-source agreements require further scope. A source and each resulting PO require independent approval.
- Shared UI components/API contracts, source-derived dashboards, linked progress, permissions and company/assignment isolation continue across browser/native entry points. The separate India demo is extended without replacing shared masters or creating another operational ledger.
- ES-020 nearby discovery uses bounded, explicit OSM/Overpass searches and the shared map renderer, independently of address geocoding. Results show provider facts, provenance/freshness, possible existing CRM matches and restricted-assignment warnings. Company policy requires allowed territory areas and provider-policy acknowledgement; public provider quotas/availability are not a production SLA. No automatic GPS capture, bulk map harvesting or prospect-master creation is introduced. ES-021 map-to-prospect capture and later potential/traffic route planning remain subsequent work.
- Technical implementation and verification instructions are recorded in `docs/EXTENDED-SCOPE-011-020.md`. Laptop and installed physical Android business UAT/sign-off by Uday, actual email delivery and real-provider operational acceptance remain pending until performed. Passing automated tests or exporting an Android bundle does not supersede that acceptance requirement.

This is an append-only implementation clarification, not a deletion or alteration of earlier requirements. Earlier target statements remain authoritative where this entry does not explicitly select an allowed alternative or document a boundary.
