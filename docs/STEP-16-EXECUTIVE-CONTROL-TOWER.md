# Step 16 — Owner / Executive Control Tower

Open **Control Tower** in the workspace navigation, or `/control-tower`.
The existing `/modules/owner` entry redirects here. The mobile Control Tower
uses the same report and evidence API. Access requires `owner.view`, which is
company-wide executive access to commercial and financial reporting. It is
included in Owner grants; administrators can assign it to an executive role.
It is not automatically given to system administrators or external users.

## Use

1. Select the period and click **Refresh control tower**. The default is the
   current company-local month through today. Periods are limited to 367 days.
2. Select Commercial, Sales performance, Inventory, Procurement, Logistics,
   Finance, Customer service, or Executive exceptions.
3. Open a KPI for its definition and paginated source records. Monetary KPIs
   show the complete contribution total, including records on other pages.
4. Under Sales performance, group by territory, executive, customer, product,
   or category. Open a territory, then a customer, then **View transaction**.
   Sales evidence retains invoice/order codes, posting date, and attribution.
5. Use the source workspace link to continue an operational workflow. The
   control tower itself is read-only and never approves, posts or synchronizes.

## Accounting basis

All money is in company currency. Finance must be activated through verified
opening balances before accounting KPIs are available. An inactive company
gets **Unavailable**, not invented revenue, cash or inventory values. A ratio
without a meaningful denominator is also unavailable.

- **Revenue:** period credits less debits in the posted SALES ledger; excludes
  GST and includes credit-note reversals.
- **Gross margin:** posted revenue less posted COGS. Product standard cost is
  not substituted for historical accounting cost.
- **Confirmed demand:** orders confirmed in the period, currently not cancelled,
  in company currency; order value includes tax and delivery. Drafts are excluded.
- **Ordering customers:** distinct customers on that confirmed demand cohort.
- **Sales breakdowns:** posted invoice/credit-note net line values. Territory
  and product category use current master assignments; executive comes from
  the originating order. Delivery charges and unattributed revenue are explicit
  groups so the breakdown reconciles. Direct SALES journals can cause accounting
  revenue to differ from invoiced net sales; they remain visible in revenue evidence.
- **AR/AP/cash/stock:** posted account balances through period end, including
  opening balances and unallocated credits. AP reverses the ledger credit sign.
- **Working capital:** AR − AP + STOCK + TRANSIT + BANK + SUPPLIER_RETURN,
  matching the Finance working-capital definition.
- **Overdue AR/AP:** dated outstanding debit documents after allocations posted
  through the selected period end; never reduced by later allocations.
- **Inventory days:** sum of daily closing STOCK balances divided by positive
  period COGS, equivalent to average stock / COGS × period days.

## Current operations and period cohorts

The report labels the current company date and selected period separately.
Physical stock, shortages, aging, slow-moving items, open POs, open SLA breaches
and executive exceptions are **current**, even when the financial period is
historical. Historical operational lifecycle states are not reconstructed.

- **Shortages:** active product / active warehouse combinations below reorder
  level using the WMS eligibility rules for active storage hierarchies. Reserved
  stock is excluded. Each quantity retains product base UOM.
- **Aging:** indicative FIFO remaining cohorts reconstructed from net product
  movements per inventory operation across the company. Internal warehouse,
  bin and bucket transfers net to zero. Opening purchase age is unknown. This
  is not physical batch tracking or expiry measurement and is not a valuation
  method; valuation remains the posted Finance ledger.
- **Slow moving:** remaining stock with no net company stock issue for 90 days;
  internal transfers do not count as sales consumption. Returns/new adjustments
  create new indicative cohorts.
- **Open PO value:** unaccepted goods × contracted line value including line
  tax, excluding header freight/charges. Approved commitments only. A zero-price
  goods line can still make a PO late.
- **Supplier quality:** fully accepted inspected receipt lines / fully inspected
  lines, for GRNs created in period. Pending QC is excluded from the denominator
  and retained in evidence. Supplier on-time performance uses fully received
  POs whose final accepted GRN was created in period, compared with due date.
- **Savings:** approved award total against the lowest comparable alternative
  quote valid at recommendation, with matching products/UOM/quantity/conversion
  and currency. Alternatives modified later are excluded. No comparable offer
  means unavailable; an expensive award shows negative savings. This is quoted
  award savings, not realized payment savings.
- **OTIF/fill/cost:** reuse canonical Logistics definitions. OTIF counts full
  delivery by original promise among due deliveries in the promise-date period.
  Fill is the mean cumulative line fulfillment ratio, avoiding mixed UOM totals.
  Freight includes approved billed-run tax; unposted own-fleet costs are excluded.
  Failed attempts are counted when recorded, even if subsequently rescheduled.
- **Complaints:** cases received in period. Complaint rate instead uses the
  delivered-order cohort: distinct orders delivered in period with a complaint
  to date / all orders delivered in period. Late complaints can change this rate.
  Response and closure SLA percentages use responses/closures in the period.
  Return counts use physical receipt events, not requested RMA quantities.
  Credit-note value includes posted notes and GST, across all credit reasons.
- **Exceptions:** accessible active automatic tasks in the common Exception
  Centre. Existing source/document permission checks remain in force. The
  dashboard does not trigger a scan; the Step 14 scheduler evaluates conditions.

## Integrity and implementation

`app/control_tower` is a read model over the existing modules. No KPI tables,
separate order database, schema changes, migrations, demo balance mutations,
external services, or new dependencies are required. Every data query is
company-scoped. The authenticated browser proxy permits only report/evidence
GETs. Responses are private and not cacheable. Complaint contact information,
private complaint descriptions and banking credentials are omitted.

`GET /api/v1/control-tower/report` returns definitions, values, dates and sales
groups. `GET /api/v1/control-tower/evidence/{key}` returns 25 source rows per
page, total contributions and customer breakdowns. Sales evidence supports
territory/customer/executive/product/category UUID filters; unknown or foreign
IDs yield no rows. Other KPIs reject sales-only filters. Fresh evidence requests
recalculate from current committed data, so newly posted transactions can change
values after the report was generated. Use Refresh to obtain current totals.

Both interfaces share TypeScript response contracts and value formatting.
Browser filters, tabs, tables and source dialogs use the common UI components.
Mobile supports period selection, all dashboards, grouping, customer and source
record drill-downs without requiring a browser layout.

## Validation

- Full backend regression: **230 passed**, including eight Control Tower tests.
  The final eight focused tests also passed after improving business names, UOM
  labels and order-line detail in the evidence view.
- Three Control Tower browser scenarios passed: API/value parity across all tabs,
  actual confirmed-order drill-down at 390px width, permission isolation, read-only
  proxy and existing owner-route redirect. The first browser run exposed a missing
  legal name in the test customer setup; the corrected three-scenario run passed.
- Shared logic: **35 passed**. Workspace TypeScript and lint passed.
- Next.js production build passed using the isolated E2E build directory.
- Android and iOS Hermes bundle exports passed. Physical-device interaction checks
  are listed separately in MOBILE-DEVICE-CHECKS.md; exports are not signed builds.
- The designated India demo reconciled all monetary KPI contributions and all
  five sales dimensions against their complete evidence. This check is read-only.
- Live API **9001** and browser **4000** report/evidence checks passed; verification
  sessions were signed out. No real-company Finance activation was performed.

Artifacts: `artifacts/step16-api-all.log`, `step16-browser-focus.log`,
`step16-demo-reconciliation.log`, `step16-build.log`, `step16-mobile-export.log`,
`step16-live-check.json`, `step16-finance-dashboard.png`, and
`step16-transaction-narrow.png`. Re-run the read-only demo contribution check with
`services/api/.venv/Scripts/python.exe scripts/check-control-tower-data.py` from
this project root. Choose a report period covering the demo transaction dates
when testing historical sample activity.

