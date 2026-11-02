# Step 20 — Data migration and India demo data

The browser workspace is **http://localhost:4000/migration** (Data migration in
the sidebar). The original milestone document remains read-only. This step uses
the masters, pricing, CRM, Sales, WMS, procurement, onboarding, Logistics and Finance
already implemented through Step 11; Steps 12–19 are not prerequisites.

## Migration workflow

1. Configure company settings, INR currency with two decimal places, GST setup and
   an open financial year. Finance must not yet be activated for an opening migration.
2. Create an opening migration project. Supply the cutover date and independently
   verified stock quantity, stock value, unpaid AR and unpaid AP control totals.
   **Edit opening controls** corrects a draft project before review.
3. Download a resource template, prepare a UTF-8 CSV and preview it. The file limit
   is 10 MB / 2,000 rows. Validation runs the existing business services in a rolled
   back transaction. The preview reports CSV line numbers, references and errors;
   it does not create business records.
4. Commit valid master batches in dependency order: supporting masters and roles,
   users, warehouse locations, products, customers/suppliers, pricing and prospects.
   Opening stock, AR and AP batches remain staged until cutover. Commit is atomic;
   any revalidation failure rolls back the entire batch.
5. Resolve errors or withdraw unused preview/staged batches. Committed masters are
   retained and corrected through their audited master forms. Reconciliation must
   show zero control differences and no uncommitted previews before submission.
6. A different authorized reviewer approves on the cutover date in the company
   timezone. The reviewer cannot have created the project or created/committed an
   opening batch. Cutover posts approved WMS adjustments, activates Finance once,
   and posts invoice-level opening AR/AP in one transaction. Any error rolls it back.

An opening project is intended for initial cutover, before operational transactions.
Existing Sales Orders, quotations, inventory ledger entries, procurement documents,
legacy credit snapshots or Finance documents block cutover. Operational Sales,
WMS, procurement and Finance commands are blocked while migration is being prepared.
An abandoned project retains imported masters but never posts staged balances.

## File conventions and protections

- Every row has a stable `source_key`, unique within a resource and company.
  Repeating the same source data skips it; changing an already imported source
  payload fails. Existing business codes can be reused only when the supplied
  values match. Imports never silently overwrite existing masters or logins.
- Use business codes and user emails from the template, not database UUIDs.
  Referenced records must belong to the same company and be active.
- Addresses, delivery addresses and contacts use quoted JSON cells. Prospect
  addresses are plain text. Separate role/category/permission code lists with `|`.
- User imports assign existing roles through normal administration checks and
  generate unreported random initial passwords. An authorized administrator must
  set a password before first login. CSVs never accept passwords or bank credentials.
- Product imports retain the existing UOM, margin, tax and reference checks.
  Pricing imports use the shared pricing configuration service, including overlap
  and quantity-slab validation. Prospect imports reuse normalized duplicate checks.
- Opening stock is in the product's base UOM, with standard cost matching the
  Product Master. Consolidate one row per SKU/bin/bucket. Available, hold and damage
  use matching bin areas. Reconciliation also groups quantities by base UOM.
- Opening AR/AP is the **unpaid balance** of each original invoice. Preserve its
  external reference, original issue date and due date; bookkeeping uses cutover
  date. Historical GST is not reclaimed or regenerated. Do not also enter these
  balances as legacy credit snapshots or fabricated PO/GRN/invoice transactions.
- Imported AR participates in aging, credit checks, statements and receipt
  allocations. Imported AP participates in aging, supplier statements, reviewed
  bank payments and capped debit notes. Finance's **Pay imported opening payable**
  action settles these documents without creating a fictitious procurement chain.
- Company-scoped permissions, command replay, optimistic versions, independent
  approvals and append-only source links/audit events protect the migration.
  Completed projects cannot be changed. CSV validation exports neutralize formulas.

## NexaHORECA India Demo

A separate **NexaHORECA India Demo** company has been provisioned in this project's
local database. The existing business company was not seeded or activated in Finance.
Use **Data migration → Download private demo login details** from the provisioning
owner's account. Sign out and use a demo login to enter the separate company.
Private credentials also exist at `var/demo-india-v1/private-logins.json`; this
folder is excluded from version control. Credentials are encrypted in the database
and downloaded only by the provisioning owner or an owner inside the demo company.
Do not put the private login file into a shared report or commit.

Demo owner: `ananya.rao@demo.nexahoreca.example.com`.
The private file also contains a second owner, Finance reviewers, field executives,
buyers, warehouse/operations staff, drivers, ten customers and five suppliers.
Customer and supplier accounts are linked to the canonical customer/supplier masters.

- Public catalogue: **http://localhost:4000/shop/nexahoreca-india-demo**.
- Public supplier form: **http://localhost:4000/supplier-registration/nexahoreca-india-demo**.
- Internal workspaces use their existing `/crm`, `/sales`, `/wms`, `/procurement`,
  `/onboarding`, `/logistics`, `/finance` and `/commerce` URLs after demo login.
- The same demo logins work in the Expo application against this shared API.

The deterministic baseline includes:

| Data | Quantity / relationships |
| --- | --- |
| Customers | 100 fictional Indian businesses, 20 each in Bengaluru, Hyderabad, Chennai, Pune and Mumbai; two delivery addresses and a named purchasing contact each |
| Suppliers | 20 fictional suppliers with categories, lead times and terms |
| Catalogue | 200 SKUs: 50 product families with four sizes/pack variations each |
| Product images | 200 original, size/material-labelled illustrations, attached to Product Master and published to the storefront |
| Supporting masters | Five territories, nine product/supplier categories, UOMs, terms, four shared price lists |
| Pricing | 800 list prices, 20 negotiated prices, 150 carton slabs, ten category discounts, three dated promotions |
| Warehousing | Three distribution centres; 18 initial operational bins plus three racked storage bins, three zones and three racks |
| Opening stock | 600 SKU/warehouse rows; 14,72,740 base units worth **₹75,34,364.80** |
| Opening AR | 40 invoice balances totalling **₹7,52,300** with original due dates |
| Opening AP | 20 invoice balances totalling **₹4,41,250** with original due dates |
| People / access | 33 named users, including ten customer and five supplier portal accounts |

Product families include paper and ripple cups, durable reusable plastic tumblers,
bagasse/kraft takeaway containers, multiple box sizes, plates, bowls, tissues,
wooden cutlery, carry bags, foil/wrap rolls, straws and hygiene supplies. Larger
variants have related costs, selling prices and carton conversions. The 200 SKUs
are the variants themselves, rather than 200 unrelated placeholder products.

The operational scenarios include 60 prospects, 20 visits/opportunities/samples,
field work plans, attendance, targets and reviewed expenses; ten quotations and
19 shared Sales Orders in different stages; customer carts, checkout and packaging
enquiries; requirements through RFQ/offer/award/PO/ASN/GRN/QC/invoice/payment;
four supplier applications in different review states; five delivery runs with
simulated GPS/POD, partial returns, failure/rescheduling, COD and freight; customer
receipts/allocations, credit/debit notes, refund, GST verification and a reconciled
bank statement. Warehouse examples include bin/warehouse transfers, damaged stock
and an independently reviewed cycle-count variance. Existing services post the
inventory and accounting effects; the seeder does not invent ledger balances.

All businesses, people and contacts are fictional. Geography is recognizable, but
addresses, images, commercial values, HSN/GST classifications, documents, bank proof
and GPS/POD are demonstration assumptions. Product images and uploaded evidence are
clearly labelled illustrations, not supplier photography or genuine compliance/POD.
Confirm real tax classifications and source evidence before production imports.

## Reproduce, resume and inspect

From `services/api`, with this project's local `.env` configured:

```powershell
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m app.seed
.venv\Scripts\python.exe -u -m app.migration.demo
```

From the repository root, render the original illustrations:

```powershell
node scripts/render-demo-products.cjs
```

Then, from `services/api`:

```powershell
.venv\Scripts\python.exe -u -m app.migration.scenarios
```

The demo loader accepts only the dedicated dataset/company it provisioned; it does
not reset or delete any company. It preserves passwords and checkpoints successful
API steps so interrupted runs can resume. Do not rename the provisioned company or
manually remove its migration source links. No mail, bank payment or external
supplier/customer notification is sent by these sample scenarios.

The browser downloads blank templates, validation CSVs, and a sample CSV ZIP with
control totals and catalogue image specifications. The generated baseline CSVs,
PNG/SVG illustrations, manifest and private access file live under
`var/demo-india-v1/`. Operational scenarios are reproduced by the API runner;
they are not imported by bypassing source services.

For an idempotence check, run `.venv\Scripts\python.exe -u -m app.migration.verify`
from `services/api`. Its acceptance report at
`artifacts/step20-demo-rerun.json` confirms that a second run adds no customer,
supplier, product, order, inventory, procurement, delivery or Finance transactions.

`artifacts/step20-demo-validation.json` records actual per-table counts and ledger
checks. Opening differences are zero; after scenarios, the trial balance difference
and stock-to-Finance difference are zero, and the inventory ledger agrees with stock
balances. Opening controls remain the approved cutover snapshot even after later
orders and settlements change current balances.

## Validation

Migration tests cover preview rollback, atomic batch commit, duplicate/changed source
keys, independent cutover, control mismatches, company scope, permission and sensitive
column checks, transaction freeze, dated AR, stock valuation, opening AP payments,
pending settlement caps and final debit-note settlement. Browser acceptance covers
the shared modal/table workflow, CSV upload, validation download, review submission,
self-approval rejection, independent approval and narrow-screen layout.

Final validation passed **176 API tests**, **57 browser tests** and **35 shared
tests**, plus web/mobile TypeScript, lint, Alembic metadata check, the Next production
build and Android/iOS Hermes exports. Logistics assertions now count dispatches
within the tested company, so another company's matching document number cannot
produce a false duplicate. The live port-4000 check also verified demo login,
reconciliation, private credential download and each first-page catalogue image as
it scrolled into view.

Evidence: `artifacts/step20-api-final.log`, `step20-browser-all.log`,
`step20-shared-tests.log`, `step20-typecheck.log`, `step20-lint.log`,
`step20-web-build-final.log`, `step20-mobile-export.log`,
`step20-live-browser.log`, `step20-demo-validation.json` and
`step20-demo-rerun.json`. Screenshots include `step20-demo-migration.png`,
`step20-demo-catalogue.png` and desktop/mobile browser acceptance captures.
Physical-device acceptance and signed app builds remain separate checks.
