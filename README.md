# NexaHORECA

Browser and mobile platform foundation for the HORECA business application.
Planning documents and original HTML references remain in `assets/`.
The original milestone document is read-only; expanded Step 1 scope and status
are tracked in `docs/STEP-1-FOUNDATION.md`.
Step 2 is implemented in `docs/STEP-2-MASTER-DATA.md`.
Step 3 pricing and commercial rules are documented in `docs/STEP-3-PRICING.md`.
Step 4 CRM and field sales are documented in [the CRM guide](docs/STEP-4-CRM-FIELD-SALES.md). Open Sales CRM at http://localhost:4000/crm.

Step 5 quotations, approvals, credit and order management are documented in [the Sales guide](docs/STEP-5-SALES-ORDERS.md). Open Sales desk at http://localhost:4000/sales.

Step 6 customer e-commerce is documented in [the storefront guide](docs/STEP-6-CUSTOMER-COMMERCE.md). Configure it at http://localhost:4000/commerce; customers browse http://localhost:4000/shop and their configured storefront URL.

Step 7 inventory and warehouse operations are documented in [the WMS guide](docs/STEP-7-INVENTORY-WMS.md). Open Warehouse at http://localhost:4000/wms or in the mobile application. Receiving, QC, putaway, reservations, picking, packing, dispatch, transfers, counts and approved adjustments share one inventory ledger.

Step 8 sourcing, supplier self-service and procurement are documented in [the SRM guide](docs/STEP-8-SRM-PROCUREMENT.md). Internal users open http://localhost:4000/procurement; linked suppliers use http://localhost:4000/supplier. Requirements, RFQs, supplier offers, approvals, POs, ASN/GRN, invoice matching and verified settlement records form one chain.

Step 9 supplier registration and onboarding are documented in [the onboarding guide](docs/STEP-9-SUPPLIER-ONBOARDING.md). Open http://localhost:4000/onboarding to configure the public registration URL, verify private compliance documents, complete independent procurement/finance/approval reviews, activate canonical suppliers and track revalidation. The mobile app provides the same workflow. Expired enrolled suppliers cannot receive new production RFQs or POs.

Step 10 Logistics is documented in [the operating guide](docs/STEP-10-LOGISTICS.md).
Open `/logistics` for delivery/run planning, GPS/POD, COD, returns, freight and KPIs;
the Expo app supplies assigned driver routes and camera POD. Delivered orders emit
invoice/collection handoff events for Step 11. Physical-device acceptance remains
pending as listed in [mobile checks](docs/MOBILE-DEVICE-CHECKS.md).

Step 11 Finance is documented in [the operating guide](docs/STEP-11-FINANCE.md).
Open http://localhost:4000/finance. Browser and native workspaces provide source-linked
AR/AP, receipts, allocations, credit/debit notes, refunds, cash/bank, reconciliation,
GST registers, party statements and working-capital reporting. Verify actual opening
books and company tax/financial-year setup before activating Finance; activation is
not performed automatically for the real company. Finance then replaces manual
credit snapshots with live ledger balances and unbilled order exposure.

Step 20 migration and the separate India demo company are documented in [the data guide](docs/STEP-20-DATA-MIGRATION.md). Open http://localhost:4000/migration for CSV templates, previews, validation, controlled opening cutover and the private demo login download. The demo contains 100 customers, 20 suppliers, 200 illustrated SKUs and linked scenarios across Steps 1–11. Its balances are isolated from the real company.

Shared browser forms, tabs, buttons and tables are documented in the [design foundation](docs/DESIGN-SYSTEM.md). Review the working components at http://localhost:4000/design-system (Component guide in administrator navigation).

Record lists place their relevant creation action above the table on the right. Related forms open in the shared modal while the list and its filters stay mounted underneath.

## Repository

```text
apps/web/              Next.js + React + TypeScript browser application
apps/mobile/           Expo + React Native + TypeScript Android/iOS application
services/api/          Shared FastAPI API, SQLAlchemy models, Alembic migrations
packages/api-client/   Generated API schema types and shared request client
packages/shared/       Navigation, permissions helpers and offline queue logic
tests/e2e/             Browser workflow tests
docs/                  Architecture, foundation scope and device checks
```

## Local requirements

- Existing Node.js 24 and Python 3.12.
- Local PostgreSQL at `localhost:5432`. Docker is not required.
- Android device/emulator or an iPhone for native app verification.

## Configure and initialize

From the repository root in PowerShell:

```powershell
./scripts/setup-local.ps1
```

This creates an ignored root `.env` with a random JWT signing key and owner
password, and `apps/web/.env.local` with the private API address. Existing files
are preserved. Configure `DATABASE_URL` and `TEST_DATABASE_URL` in root `.env`.
Use `.env.example` as a guide; database passwords must be URL-encoded if they
contain URL-reserved characters. Keep test and application databases separate.
The configured application database is `horecanexa`; the dedicated test database
is `horecanexa_step1_test`.

Install JavaScript workspaces from the root:

```powershell
npm ci
```

Initialize the backend:

```powershell
cd services/api
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m app.prepare_database
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m app.seed
```

`app.prepare_database` creates only the configured application and test databases
when missing; it never drops data. It needs PostgreSQL database-creation rights
when a database does not exist. You can create the databases manually instead.
The seed command installs the standard roles and a bootstrap owner, preserving
existing passwords. Nothing creates application tables at API startup: schema
changes go through Alembic.

## Run browser and API

Terminal 1, from the root:

```powershell
cd services/api
./.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 9001
```

Terminal 2, from the root:

```powershell
npm run dev:web
```

- Browser: http://127.0.0.1:4000
- API documentation: http://127.0.0.1:9001/docs
- Liveness: http://127.0.0.1:9001/api/v1/health
- Database/migration readiness: http://127.0.0.1:9001/api/v1/ready

Owner email: `owner@nexahoreca.com`. Read `BOOTSTRAP_ADMIN_PASSWORD` locally from
root `.env`; it is generated, not a default password stored in source control.
The address is a local login identifier; this setup sends no email.

Browser requests use a Next.js server route to reach FastAPI. Access and refresh
tokens stay in HTTP-only cookies; they are never returned to browser JavaScript.
`API_URL` in `apps/web/.env.local` is a server setting. Set `APP_ORIGIN` to the
public HTTPS browser origin behind a production reverse proxy. Cookie-authenticated
mutations require a matching Origin header. Native apps call FastAPI directly
using bearer tokens.

## Add a staff account

From `services/api`:

```powershell
./.venv/Scripts/python.exe -m app.manage create-user --email sales@example.com --name 'Sales Executive' --role sales_executive
```

The CLI prompts for the password and confirmation. Available roles are listed by
`--help`. Users are created in the bootstrap owner's company. You can also create
and manage staff in **Users**, configure company roles in **Roles & permissions**,
and review changes in **Audit history**. Public registration is disabled.

## Master data and administration

Open http://127.0.0.1:4000/masters to maintain shared products, customers,
suppliers, warehouses, locations and supporting masters. Open `/admin` for company
and tax settings, financial years and numbering sequences. Access follows your
role. The native app's Master Data area browses the same live records.

Run `scripts/setup-local.ps1` when upgrading an existing setup to add the ignored
`DATA_ENCRYPTION_KEY`, then install backend requirements, apply migrations and
run `python -m app.seed`. Keep the encryption key with secure database backups;
changing it prevents decryption of existing supplier bank accounts. Product files
are stored in ignored `var/uploads/` and must be backed up alongside PostgreSQL.

Recommended initial configuration: company/tax settings → financial year →
categories, UOMs, tax codes, payment terms and territories → warehouse locations →
users → products, customers and suppliers. Common UOMs, customer classifications,
payment terms and a standard price-list header are seeded without creating fake
business records. See `docs/STEP-2-MASTER-DATA.md` for conventions and boundaries.

## Pricing and commercial engine

Pricing administration and the basket calculator are available at
http://127.0.0.1:4000/pricing. CRM, Sales Orders and Customer Commerce also offer
the same shared price enquiry. Configure product/UOM price-list items, customer
agreements, slabs, promotions and commercial thresholds there. Product standard
cost/selling price are per base UOM; explicit item prices use their selected UOM.
The mobile home screen includes an online Price enquiry for permitted staff.
See `docs/STEP-3-PRICING.md` for calculation precedence, approvals and API examples.

## Run the mobile app

Copy `apps/mobile/.env.example` to `apps/mobile/.env.local` and configure
`EXPO_PUBLIC_API_URL`:

- Android emulator: `http://10.0.2.2:9001/api/v1`.
- Physical device: `http://YOUR_COMPUTER_LAN_IP:9001/api/v1`, with phone and PC
  on the same network. Start FastAPI with `--host 0.0.0.0` for this case and
  allow the selected port through the local firewall.
- Distributed builds: an HTTPS API address reachable by the device.

This public variable contains an address only, never database credentials or JWT
signing secrets. Restart Expo after changing it.

```powershell
npm run dev:mobile
```

The app uses Expo Router. Sign in with the same account as the browser. A refresh
token and cached user profile are kept in device secure storage; access tokens
stay in memory. Offline notes use SQLite and remain partitioned by company/user.
A returning authenticated user can capture notes offline. First sign-in requires
connectivity. Server authorization is always rechecked during synchronization.

Use a native development build to validate all device integrations. The EAS
profiles in `apps/mobile/eas.json` define development, internal preview and
production build modes. EAS account/project setup, signing credentials, cloud
builds and app-store publication are not performed by this foundation setup.
Background location is not enabled. See `docs/MOBILE-DEVICE-CHECKS.md`.

## Checks

Root:

```powershell
npm run generate:api
npm run typecheck
npm run lint
npm run test:shared
npm run build:web
npm run test:e2e
```

Mobile lint, from `apps/mobile`:

```powershell
npx expo lint
```

Backend, from `services/api`:

```powershell
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m alembic check
./.venv/Scripts/python.exe -m pip check
```

Backend and browser tests use `TEST_DATABASE_URL`, never the application database.
Tests refuse a database name that does not end in `_test`. Backend integration
tests roll back their data. Browser tests maintain their own test company and
accounts there; they start a separate API on 8011 and a browser server on 3005.
The browser checks use installed Microsoft Edge in headless mode.

Regenerate API types after changing backend schemas:

```powershell
cd services/api
./.venv/Scripts/python.exe -m app.export_openapi
cd ../..
npm run generate:api
```

## Foundation boundaries

The browser shell exposes only granted modules. Implemented business workflows are listed above; remaining module pages identify
future workflow scope. Server endpoints
also enforce permissions, active sessions and company scoping.

The field-note workspace is a small cross-platform synchronization exercise.
Each operation carries a stable ID and its original account/company. Successful
retries return the original receipt; changed content or account mismatch is
rejected. Network failures remain pending; validation/permission/conflict failures
need review. Sync runs while the application is open/active, with manual retry.
Browser queue persistence uses IndexedDB; native persistence uses SQLite. Browser
capture works offline after the workspace has loaded; an offline browser cold
start is not implemented. Signout asks before discarding unsynchronized notes.

Pricing, commercial approval, credit, inventory and procurement use shared backend services. WMS owns stock postings; supplier invoices and verified settlement vouchers now belong to the shared procurement chain. Customer invoicing, bank execution and general-ledger accounting remain later finance work.
Offline new-order entries synchronize as server drafts and require explicit online confirmation. Before Finance activation, credit positions remain explicitly verified; after activation, credit checks use the live Finance ledger. Stock-changing warehouse actions require an online connection. See the Step 7 guide for inventory authority and reconciliation boundaries.
Product/expense attachments and CRM visit-note drafts have their own business workflows. Remote push delivery, background tracking and other business-record
synchronization are not implemented by the foundation note transport.

Architecture references: [FastAPI security](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/),
[SQLAlchemy](https://docs.sqlalchemy.org/en/20/orm/),
[Next.js](https://nextjs.org/docs/app/getting-started/installation), and
[Expo monorepos](https://docs.expo.dev/guides/monorepos/).

Current validation (Step 11): a 164-test full API regression run passed, followed
by all 16 final Finance API tests (including six cases added after that run).
All 35 shared/client tests pass. The 56-scenario browser run passed 55; its sole
failure was the changed Finance access-denied wording. After restoring the shared
message, all seven foundation browser checks passed, covering that failed case.
Finance's complete browser flow and desktop/mobile-width screenshots pass.
Web/mobile lint and TypeScript, the final web production build, Android/iOS Hermes exports, Alembic consistency,
and authenticated Finance catalog/status checks on 9001/4000 pass. Final build
results and acceptance boundaries are in the Step 11 guide. Physical-phone
acceptance and signed native builds remain pending. Open dependency audit findings
are documented in `docs/DEPENDENCY-NOTES.md`.









Record lookups now use one shared autocomplete input across browser and mobile
forms. Type to search, select an existing result into the same input, or clear it.
Multi-select references use removable chips. Unmatched drafts show an error and
are rejected before API submission or offline order persistence. See the
[shared component rules](docs/DESIGN-SYSTEM.md#searchable-record-references).

Step 12 adds [Customer Service & Returns](docs/STEP-12-CUSTOMER-SERVICE.md):
order-aware categorized complaints, SLA/dashboard, independently approved RMAs,
warehouse receipt/inspection/disposition, canonical replacement orders and Finance
credit/refund links. Open `/service` for staff or `/support` for business customers.
The storefront and mobile shop include **Complaints & returns**. Resend SMTP uses
the private local mail configuration; customer tracking links are emailed through
a durable outbox. Sample recipients on reserved example domains are suppressed.
See the Step 12 guide for the workflow, accounting boundaries and device checks.

Step 12 adds [Customer Service & Returns](docs/STEP-12-CUSTOMER-SERVICE.md):
order-aware categorized complaints, SLA/dashboard, independently approved RMAs,
warehouse receipt/inspection/disposition, canonical replacement orders and Finance
credit/refund links. Open `/service` for staff or `/support` for business customers.
The storefront and mobile shop include **Complaints & returns**. Resend SMTP uses
the private local mail configuration; customer tracking links are emailed through
a durable outbox. Sample recipients on reserved example domains are suppressed.
See the Step 12 guide for the workflow, accounting boundaries and device checks.

Step 13: [Central Approval Engine usage and configuration](docs/STEP-13-CENTRAL-APPROVALS.md).

Step 14: [Notifications, Tasks & Exceptions](docs/STEP-14-TASKS-AND-EXCEPTIONS.md).

Step 15: [Document Management](docs/STEP-15-DOCUMENT-MANAGEMENT.md).

Step 16: [Owner / Executive Control Tower](docs/STEP-16-EXECUTIVE-CONTROL-TOWER.md). Open `/control-tower` for live transaction KPIs and evidence drill-downs.

Step 17: [Reporting & Analytics](docs/STEP-17-REPORTING-AND-ANALYTICS.md). Open `/reports` for shared business reports, filters and CSV/Excel exports.

Step 18: [Audit, Security & Business Controls](docs/STEP-18-AUDIT-SECURITY-AND-BUSINESS-CONTROLS.md). Open **Security** in the account header or `/admin/security` for password/session controls; `/admin/audit` for company audit history. The guide includes encrypted database/upload backups and isolated restore checks.

Step 19: [Cross-Module Business Events](docs/STEP-19-BUSINESS-EVENTS.md). Open **Business events** or `/events` to monitor automatic business handoffs, resolve prerequisites, review history and retry failures.

Step 21: [Testing & UAT guide](docs/STEP-21-TESTING-AND-UAT.md), including five integrated business chains, test commands and physical-device acceptance. [UAT execution and sign-off](docs/UAT-SIGN-OFF.md) records automated evidence separately from pending business-user approvals.

Step 24: [Reverse Auction Foundation & Configuration](docs/STEP-24-REVERSE-AUCTION-FOUNDATION.md). Open **Supply Chain → SRM & Sourcing → Reverse auctions** or `/auctions`. Deployment and go-live remain on hold.

Step 25: [Supplier Qualification & Invitations](docs/STEP-25-AUCTION-SUPPLIER-QUALIFICATION.md). Open an auction for its participant table and invitation modal. Suppliers use **My auction invitations** at `/supplier/auctions`. Step 26 adds live bid submission.

Step 26: [Live Bidding & Auction Controls](docs/STEP-26-REVERSE-AUCTION-LIVE-BIDDING.md). Published eligible auctions open by server time; suppliers bid from their invitation and buyers use the live console. Older publications need a revised approval for the explicit live rules. Step 27 adds evaluation and award integration.

Step 27: [Evaluation, Independent Award & Standard PO](docs/STEP-27-AUCTION-EVALUATION-AWARD-PO.md). Closed full-basket auctions compare accepted item-price evidence and use the common award approval inbox. Final approval creates one standard draft PO without re-entry; normal PO approval and downstream procurement continue. Older publications need revised pre-bid evaluation rules and fresh bids. Step 28 analytics/UAT remains separate.

Step 28: [Auction Dashboards, Testing & UAT](docs/STEP-28-AUCTION-DASHBOARDS-TESTING-UAT.md). Open **Reverse auctions → Dashboard & reports** for participation, approval queues, recorded-baseline negotiated savings and CSV/Excel reports. The native supplier portal includes auction participation and online bidding. [Auction UAT execution and sign-off](docs/AUCTION-UAT-SIGN-OFF.md) records technical evidence separately from the user’s pending Android/laptop business acceptance. Deployment/go-live remain on hold.

[Organisation units, positions & user assignments](docs/ORGANISATION-POSITIONS.md): open **Users & Roles → Organisation** or `/admin/organisation` to create units/sub-units, positions and dated assignments with retained history. Position types and occupants do not grant security roles or permissions.
