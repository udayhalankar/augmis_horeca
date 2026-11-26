# Step 17 — Reporting & Analytics

Open **Reports & Analytics** in the workspace navigation or `/reports`.
Refresh an existing browser session after installing the new permission grants.
The mobile Reports entry uses the same authenticated reporting API and supports
filters, grouping, record details, CSV/Excel export and the native share sheet.

## Common reporting layer

`app/reporting` contains report definitions, canonical fact adapters, authorization,
filtering, totals, grouping, pagination and export. Browser and mobile interfaces
format results; they do not recalculate business figures. Executive projections
now live in this layer too. The previous `control_tower.service` module remains a
compatibility entry point. Both invoiced-sales reports and Control Tower invoiced
net sales call the same `reporting.facts.invoiced_sales` function.

Finance aging and GST reuse canonical Finance report services. Deliveries use
canonical cumulative POD quantities. Inventory closing quantities reconstruct
Inventory Ledger history instead of pretending current balances are historical.
No report creates a posting, refreshes a procurement requirement or changes stock.
There is no separate analytics transaction store and no schema migration.

## Available reports

| Function | Reports |
| --- | --- |
| Sales | Sales order lines; quotation revisions; invoiced net sales |
| CRM | Prospect directory; field visits; opportunity pipeline |
| Inventory | Closing stock balances; inventory movement ledger |
| Procurement | Purchase order lines; goods receipt and QC |
| Logistics | Delivery performance; freight billing |
| Finance | Posted journal; receivables aging; payables aging; GST register |
| Customer Service | Complaints and SLA; physical return receipts |

Each report publishes its row basis and supported filters. For example, saved
quotation revisions are distinct offers, not cumulative earned revenue; requested
RMA quantities do not become physical returns. Order reports include current
draft/cancelled statuses explicitly. Posted Finance reports require Finance
activation through verified opening balances; an inactive company receives the
existing setup message, not fabricated zero accounting figures.

## Run and analyze a report

1. Select a function and report.
2. Leave dates blank for all available history through today, or select a start
   and/or end date. A blank start means all history through the selected end;
   a blank end means through today. Future end dates and reversed dates are rejected.
   Use **Full report** to clear all date/entity filters and grouping.
3. Choose supported territory, role, customer, supplier and product filters using
   the shared searchable input. Existing masters are required; arbitrary new
   text cannot become a filter value. Empty entity filters mean all accessible
   entities. A syntactically valid foreign/unknown ID matches no rows.
4. Optionally group by one of the report's supported business dimensions.
5. Click **Run report**. Totals and groups cover every matching row, including
   later pages. Tables show 25 rows by default; the API permits up to 100 per page.
6. Open **View record** for all selected report columns and the source workspace.
7. Use **Export CSV** or **Export Excel** above the results. Editing filter inputs
   does not change an export until **Run report** applies the new filters.

Unsupported filters, unknown request parameters, repeated query parameters and
unsupported groupings are rejected instead of silently returning an unfiltered
report. Screens remain paginated while totals and CSV include every authorized
matching row. There is no 10,000-row reporting cutoff. Excel supports up to
1,048,575 data rows plus its column heading per worksheet; a larger Excel export
is rejected with a CSV alternative, never silently truncated. Changing reports resets filters so unsupported values are
not carried across report types.

## Date, role and aggregation definitions

- Flow reports use their stated transaction timestamp or posting date, interpreted
  in company timezone. A visit uses its start; a delivery uses original promise;
  freight uses the run date; receipt reporting uses GRN creation.
- Closing stock and AR/AP aging use **period end as the balance date**. Period
  start does not discard opening history. AR/AP subtract only allocations posted
  through that date. Stock availability applies current product/UOM/storage
  hierarchy eligibility to the historical physical quantities.
- Lifecycle, assignment, master names, classifications and QC state are current,
  unless the definition explicitly uses a saved transaction/revision snapshot.
  These reports do not reconstruct historical approval/assignment states.
- Role filters match the **current role membership of the responsible colleague**
  recorded for that report. Sales uses the originating executive; CRM uses its
  executive; movements use the ledger actor; procurement uses buyer/receiver;
  deliveries use creator; freight uses creator; journals use posting actor;
  GST uses document creator; service uses assignee, otherwise creator. AR aging
  uses the customer's current assigned executive. AP aging and closing stock do
  not invent a responsible role. A colleague with multiple roles contributes one
  row when any selected role matches; role is not offered as a grouping that
  would duplicate a colleague's transactions.
- Money totals are separated by currency. Quantities are separated by UOM;
  pieces and cartons are never summed into one quantity. Product-specific UOM
  conversions use the stored sales/base-UOM quantities specified by each report.
- Gross order/PO line totals exclude header delivery/freight charges; their
  definitions say so. Invoiced net sales includes explicit delivery/unallocated
  groups to reconcile to invoice net. Finance journal product filters match
  explicit canonical product attribution, without allocating unassigned ledger
  entries speculatively.
- Probability-weighted CRM pipeline is an estimate, not booked revenue. Open
  visits have no elapsed duration. Pending tax classification is retained as an
  unclassified GST column so tax splits remain inspectable.

## Export behavior

Exports run the same authorization, filters, source adapters and aggregation as
the report screen, and include **all matching rows**, not just the current page.
They rerun against the latest committed data: newly posted transactions can
change results after a screen was generated. Refresh before reconciling an
actively changing company. The Excel details sheet records generation time,
company, company timezone, period, filter names, basis, row count and totals.

CSV is UTF-8 with BOM and standard quoted cells, with a single header and data
rows for machine reuse. Formula-like user text is prefixed with an apostrophe;
genuine negative numeric amounts remain numeric. Excel is an actual `.xlsx`
SpreadsheetML workbook with data and details sheets, frozen heading and filter
row. Text uses inline string cells rather than formulas, macros or external
links. Values beyond Excel's 15-digit numeric precision are preserved as text.
Dates remain explicit ISO text, avoiding ambiguous spreadsheet date parsing.
The XLSX writer uses the Python standard library; no new dependency is required.

PDF / print-ready output and scheduled delivery remain **planned**, as requested
in 17.11 and 17.12. No nonfunctional PDF buttons, scheduler or email dispatch are
introduced in this step.

## Access and operation

Reports require `reports.view`, `reports.<function>.view` and the relevant
underlying source permission. Sales and CRM retain their executive row scopes.
Logistics reporting requires company-wide Logistics access. External customer,
supplier and driver portal identities cannot use management reporting, including
through an export URL. Company filters cannot be supplied or overridden.
Lookups and include-ID hydration follow company/source scope. Private complaint
contacts/descriptions and banking credentials are excluded from report columns.
Responses and exported files are not publicly cacheable.

Owners and auditors receive reporting grants within their existing source access.
Staff roles receive reports for their functions. Administration by itself does
not grant business reporting. Existing passwords, custom roles, business masters
and ledger balances are preserved. Refresh built-in permission definitions with:

```powershell
# From services/api
.venv\Scripts\python.exe -m app.reporting.install
```

API endpoints: `/api/v1/reports/catalog`, `/run/{key}`,
`/lookups/{key}/{kind}`, and `/export/{key}/{csv|xlsx}`. They are GET-only.
The browser proxy allows only those known report paths and streams authenticated
CSV/XLSX downloads. Native exports use existing Expo file/sharing modules and
remove temporary cache files after sharing.

## Validation

- Full backend regression: **242 passed**, including 12 reporting tests and the
  eight existing Control Tower tests. Coverage includes all 18 provider contracts,
  source/company/executive access, role filters, company-local date boundaries,
  historical stock, distinct UOM totals, grouping, full multi-page exports,
  CSV/XLSX formula handling, row limits and deferred endpoint rejection.
- The first full run had 239 passes and one old navigation expectation that did
  not include the newly authorized Reports entry. That expectation was updated;
  the final full run passed all 242 tests.
- Focused browser regression: **9 passed** across Reporting, Control Tower and the
  common design system, including entity/role filters, groups, both downloads,
  a narrow-screen record modal, access denial and existing module redirects.
- Shared logic: **35 passed**. Workspace TypeScript and lint passed.
- Next.js production build passed in the isolated E2E build directory; the live
  port 4000 development output was preserved.
- Android and iOS Hermes bundle exports passed. Physical-device share-sheet and
  interaction checks remain in MOBILE-DEVICE-CHECKS.md; exports are not signed
  builds or physical-phone acceptance.
- The designated India demo verified every provider and both export structures,
  including 743 inventory movement rows, 416 journal legs, posted invoices,
  credit notes, visits and physical return receipts. Invoiced sales reconciled
  with the shared executive calculation. No demo transactions were modified.
- A read-only live demo browser check verified populated territory grouping,
  CSV/Excel downloads and a narrow-screen record on port 4000, with no page errors.
- Local API **9001** and browser **4000** report/export checks passed. Test servers
  on 8011/3005 were stopped and verification sessions signed out. No real-company
  Finance activation was performed.

Artifacts: `artifacts/step17-api-all-retry.log`, `step17-browser-focus.log`,
`step17-typecheck.log`, `step17-lint.log`, `step17-build.log`,
`step17-mobile-export.log`, `step17-demo-reconciliation.json`,
`step17-live-check.json`, and `step17-live-browser.log`. The populated demo
screenshots are `step17-demo-revenue-report.png` and
`step17-demo-report-narrow.png`; example reports are
`step17-demo-invoiced-sales.csv` and `step17-demo-invoiced-sales.xlsx`.

The read-only designated India demo check is available from the project root:

```powershell
services\api\.venv\Scripts\python.exe scripts/check-reporting-data.py
```

It checks all 18 populated report providers, row parity for CSV, XLSX parts, and
invoiced-sales parity with the executive calculation. It does not seed or alter
the company's transactions.

## Full-report behavior update

Blank dates now include all available source history, rather than defaulting to
this month. Empty entity filters include all records within the user's existing
company/source permissions. The browser and mobile retain visibly blank date
inputs for this mode; effective period end is shown as today. Paging and exports
preserve the original blank date selection, and **Full report** clears prior
filters. Explicit date ranges may span multiple years. GST reuses canonical
Finance calculations in consecutive non-overlapping date windows for full-history
registers. The previous 10,000-row cap has been removed; Excel's actual worksheet
limit is enforced separately, while CSV includes all matching rows.

Verification of this update: 22 focused reporting/Control Tower API tests and six
browser tests passed. Workspace type checking, lint, production web build and
Android/iOS JavaScript exports passed. Read-only India demo checks verified all
18 providers and their CSV/XLSX outputs.
