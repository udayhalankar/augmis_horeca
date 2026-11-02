# Step 2 — Master Data & Administration

Implemented on the existing local PostgreSQL foundation. The original milestone
file in `assets/` remains unchanged.

## Scope

| Area | Delivered behavior |
| --- | --- |
| Products | Canonical SKU/code, name, description, category/subcategory, base/purchase/sales UOMs and conversion factors, HSN/SAC, tax code/GST percentage, standard cost and selling price, minimum margin, reorder level/safety stock, active and commerce-publish flags, authenticated image/document attachments. |
| Customers | Canonical business code, trading/legal names, restaurant/cafe/hotel/caterer classification, GSTIN, billing address, multiple delivery addresses and contacts, territory, sales executive, A/B/C/D class, credit limit, terms, price-list header, tax status and active/blocked status. |
| Suppliers | Canonical supplier code, legal/contact/address details, GSTIN/PAN, supplied categories, payment terms, lead time, restricted bank information, onboarding status and pending/approved/blocked state. |
| Warehouses | Warehouses, zones, racks and bins. Zones/bins support storage, receiving, dispatch, returns, hold and damage area types. Location ancestry is checked on the server. |
| Supporting masters | UOMs, tax codes, payment terms, territories, customer types, supplier categories, product categories, price-list headers, vehicles, drivers and transporters. |
| Numbering | CUSTOMER, SUPPLIER, QUOTATION, SO, RFQ, PO, GRN, DELIVERY, INVOICE, RECEIPT, RMA and CREDIT_NOTE, plus codes for the other master types. Editable prefix, padding, active state and advancing next value; non-consuming previews. |
| Administration | Staff creation/editing, activation, password setting, role assignment, company-specific roles, permission selection, company/tax settings, financial years and searchable company audit history with before/after values. |
| Browser | Permission-aware master catalogue, search/status filters, pagination, create/edit/view forms, repeatable addresses/contacts, searchable reference selection, file upload/download/removal and administration forms. Responsive browser layouts are included. |
| Mobile | Native Master Data catalogue, searchable/paginated lists and detail views using the same authenticated API and IDs. Online access is required for these live master views; master administration is performed in the browser. |

## Shared record contract

`app/masters/models.py` defines real relational tables for each canonical master.
Other business modules must reference these UUIDs rather than creating parallel
Product, Customer or Supplier tables. Company-scoped codes are unique; codes
cannot change after creation. Inactive/blocked records remain available for
history. No master hard-delete API is exposed.

Routes are `/api/v1/masters/{resource}` and `/api/v1/masters/{resource}/{id}`.
Each fixed resource has its own Pydantic input and typed OpenAPI response. Lists
support `q`, `active`, `page`, `page_size`; lookups expose only company-scoped IDs,
codes, names and active state. The browser uses metadata from `/masters/catalog`
to build forms, while domain storage remains typed and relational. TypeScript
types are generated into `packages/api-client/src/schema.d.ts`; exported product,
customer, supplier and warehouse input types are available to future interfaces.

Updates require the last loaded `version`; concurrent/stale edits return 409.
Reload before reconciling changes. PostgreSQL row locks protect updates and
sequence allocation. Business writes and their audit records commit together.
The number allocator is a service called within a transaction, not a public
endpoint that consumes numbers speculatively. Failed writes roll back allocation.
Future document modules must call it when saving their documents. No fiscal-year
reset is performed automatically.

Purchase `conversion_factor` means **base units per purchase unit**;
`sales_conversion_factor` means **base units per sales unit**. A conversion must
be 1 when the corresponding UOM equals base UOM. Prices/costs are standard master
values; minimum margin is a stored percentage. Transaction pricing, margin
approval, stock calculations and reorder automation belong to later workflows.
Decimal arithmetic is used on the server; decimal API values serialize as strings.

Customer delivery addresses and contacts have stable IDs. Removing one from an
edit deactivates it rather than deleting it. IDs from another customer are
rejected. Tax identifiers are checked for format; external GST/PAN verification
and tax determination are not implemented here. Product GST must match a chosen
tax code. No tax rates are guessed or seeded. Step 2 introduced shared price-list
headers/currency; Step 3 now adds item prices and commercial rules in
`STEP-3-PRICING.md`.

## Access and sensitive fields

Each master group has separate `.view` and `.manage` permissions. Standard role
templates are seeded idempotently; system roles are immutable through the API.
Company roles cannot affect another company and cannot grant authority beyond
the acting administrator. Owner authority is reserved for the system Owner role.
Owner changes are protected, at least one active owner is retained, and users
cannot deactivate themselves or change their own role assignments. Passwords are
hashed; resetting a password revokes the user's active sessions.

Supplier account numbers use Fernet authenticated encryption with the separate
ignored `DATA_ENCRYPTION_KEY`. Routine reads show a masked account to authorized
users. Revealing an account requires `masters.supplier_bank.view` and is audited;
changes require `.manage`. An empty account field preserves the saved account;
the explicit Clear bank account checkbox removes it. Unauthorized users cannot
read or replace bank fields. Audit snapshots redact account/holder/IFSC data and
never include passwords, hashes or encrypted account material.

Product files require product permission, tenant/product ownership and an active
attachment. The API accepts nonempty PNG/JPEG/WEBP/PDF/UTF-8 text files up to 10 MB,
checks signatures/extensions, uses generated storage keys and serves downloads
with attachment disposition. Removal deactivates metadata and preserves the
stored file for history. Files live in `var/uploads/`; back up both the directory
and database. Scalable object storage and malware scanning are later deployment
enhancements. The browser proxy bounds JSON/multipart requests, forwards queries,
and checks Origin on POST/PUT/DELETE while keeping tokens in HTTP-only cookies.

## Local setup and verification

The migration is `0c1f2e26bc5c_master_data_and_administration.py`. It upgrades
existing roles/users without resetting passwords. Run from `services/api`:

```powershell
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m app.seed
./.venv/Scripts/python.exe -m pytest -q
```

Run `scripts/setup-local.ps1` first if upgrading a workspace without the bank
encryption key. Existing configuration is preserved. Seeding preserves custom
roles, business data, edited defaults and all existing passwords. Seeded support
records are EA/CTN/KG/L, restaurant/cafe/hotel/caterer types, ADVANCE/COD/NET7/NET15/
NET30 terms and STANDARD price-list header. Configure real company settings,
financial year, tax codes, categories, warehouses and staff before business data.

Validation includes PostgreSQL API integration tests, browser workflows using the
separate test database, shared client/queue checks, TypeScript, ESLint, Next.js
production build, Alembic schema comparison and Python dependency consistency.
Verified: 30 PostgreSQL integration checks, 14 browser workflows and 9 shared
utility/client checks (53 total), ESLint and TypeScript across browser/mobile/
shared packages, the Next.js production build, Android/iOS Hermes bundle exports,
Alembic schema comparison and `pip check`. Physical Android/iOS acceptance remains
on `MOBILE-DEVICE-CHECKS.md`; bundle exports are not signed APK/IPA releases.

Step 2 supplies canonical masters for subsequent modules. CRM, order processing,
procurement, stock movements, finance postings, commerce publishing and their
offline business commands will consume these records when those milestones are
implemented. A publish flag does not itself publish a storefront.
