# Step 21 — Testing and user acceptance

Technical verification and business acceptance are separate gates. This pack covers the implemented platform through Step 20. Automated business chains use the actual API, PostgreSQL, inventory ledger, accounting services and durable event dispatcher. No business handler is mocked in `test_uat_chains.py`.

## Safe execution

Run from this project only. API and browser tests require `TEST_DATABASE_URL` pointing to a separate database ending `_test`; both runners reject the application database. Do not run them together: browser setup seeds that same test database. Background schedulers and outbound email are disabled for automated tests. Business records in acceptance/performance tests roll back; committed concurrency fixtures deactivate their isolated companies afterward.

```powershell
# From services/api
.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider
# Focused business chains and performance
.venv\Scripts\python.exe -m pytest tests/test_uat_chains.py tests/test_performance_baseline.py -q --tb=short -p no:cacheprovider

# From repository root, after API tests finish
npm run test:shared
npm run test:components
npm run typecheck
npm run lint
npm run test:e2e
# Stop browser test servers before building (they share .next-e2e).
$env:NEXAHORECA_E2E='1'
npm run build:web

# From apps/mobile: native bundles only (the browser app is Next.js)
$env:EXPO_OFFLINE='1'
..\..\node_modules\.bin\expo.cmd export --platform android --max-workers 2 --output-dir ../../artifacts/step21-mobile-android
..\..\node_modules\.bin\expo.cmd export --platform ios --max-workers 2 --output-dir ../../artifacts/step21-mobile-ios
```

Playwright runs Edge on desktop and selected narrow/mobile browser viewports. It uses ports 3005/8011, keeping application ports 4000/9001 separate. On Windows, if managing the servers explicitly, use `scripts/run-test-api.py`, Next dev with `API_URL=http://127.0.0.1:8011`, `NEXAHORECA_E2E=1`, port 3005, and run Playwright with `NEXAHORECA_E2E_REUSE=1`. Stop only those test processes afterward. Never kill an unrelated server.

## Coverage map

| Requirement | Evidence and boundary |
| --- | --- |
| 21.1 Backend unit tests | Pricing arithmetic, report totals/export encoding, audit/security validators and business rule helpers in the module test files. |
| 21.2 Service tests | Each module's service transitions, immutable postings, rollback and idempotent command receipts. |
| 21.3 API integration | Real FastAPI requests and PostgreSQL constraints across `services/api/tests`; migration runs to current head. |
| 21.4 Frontend components | `apps/web/tests/components/primitives.test.tsx`: shared buttons, field labels/control association, native tables, empty state and escaping. Static rendering; interactive behavior is tested in Playwright. |
| 21.5 End-to-end | `test_uat_chains.py` follows canonical records across modules; Playwright covers browser journeys and real API calls. The entire chain is API-driven, rather than claiming one browser test clicks every module. |
| 21.6 Roles | Foundation and module suites test tenant isolation, external/customer/supplier scope, denied writes, live permission changes and independent approval. |
| 21.7 Workflows | Five critical chains below, plus approvals, escalation, delivery failure/partial delivery, refund and replacement branches. |
| 21.8 Finance | `test_finance.py`, pricing/sales/service tests: GST, UOM rounding, partial credits, allocations, refunds, AP payment and balanced double-entry postings. |
| 21.9 Stock | WMS unit conversions, hold/transit buckets, race-safe reservations, returns and ledger/balance reconciliation in acceptance chains. |
| 21.10 Concurrency | Real separate SQLAlchemy sessions/threads: last-unit stock reservation, credit exposure, repeated order/attendance commands, sequence allocation, price overlap, competing invoice matches/payments, rate limits and two outbox workers. |
| 21.11 Performance | `test_performance_baseline.py`: 200 products, 100 customers, 25 draft orders/report lines, five endpoints, warmup then 20 reads each. Reports p50/p95/max. Local serial ASGI/PostgreSQL check; excludes network/TLS/browser latency. Provisional regression limits p95 <2s and max <5s; production load/capacity remains a deployment acceptance item. |
| 21.12 Browser/mobile | Full Edge suite, responsive layouts, tabs/dialog focus, reference combobox selection/error handling; workspace TS/lint and Android/iOS bundle exports. Native device functions require the physical-device checklist below. |
| 21.13 UAT | Business scripts and expected results below; execution records must identify actual testers. |
| 21.14 Defects | Record observed product defects, fix and rerun affected tests; keep unresolved business/device gaps explicit. |
| 21.15 Sign-off | Authorized business owners complete `UAT-SIGN-OFF.md` after execution. Automated tests cannot sign for them. |

## Critical chain mapping

| Chain | Automated evidence | Required final result |
| --- | --- | --- |
| E-commerce → SO → pick → delivery → invoice → collection | `test_order_to_real_pod_collection_and_return_credit[ecommerce]` | Checkout retry retains one SO; event reserves; picking/packing creates delivery; driver submits GPS/photo POD; one invoice ₹118; independently approved receipt allocated; AR ₹0, cash ₹10,118. |
| CRM quote → SO → delivery | Same parameterized test `[crm]` | Real CRM opportunity linked to quote; conversion retains quotation ID; same SO is reserved/picked/packed and delivered through real POD, then settled. |
| Stock shortage → PR → RFQ → PO → GRN → stock | `test_stock_shortage_through_sourcing_receipt_match_and_bank_payment` | WMS refresh creates net stock demand; PR uses that exact requirement, independent approval precedes RFQ/PO; accepted receipt put away; 12 units reconciled to ledger. |
| PO → GRN → supplier invoice → match → payment | Same procurement acceptance test | Match references actual GRN; one canonical AP invoice ₹861.60; independently checked bank voucher; AP ₹0, bank ₹9,138.40. |
| Complaint → RMA → warehouse → credit/replacement | Order acceptance test continues through return and credit; `test_customer_service.py` covers delivered replacement and approved refund branches | Approved RMA, physical receipt/inspection/restock, independent credit approval precedes closure; stock returns to 20 units. Paid original invoice produces customer credit AR −₹118, available for refund/allocation; never represented as cash refunded. |

All acceptance chains reconcile each stock balance/reservation to its ledger and check zero trial-balance difference. The event dispatcher runs repeatedly to check replay-safe handoffs. Existing event tests separately verify rollback, retry, dead-letter history and concurrent dispatch.

**Replenishment behavior to review in UAT:** the implemented shortage event creates a net procurement requirement. A buyer creates/submits the PR from it, then an independent approver approves. Automatic draft PR creation requested in extended scope is not established by these tests and must not be represented as delivered. The extended scope and original milestone remain unchanged by this pack.

## Business-user UAT scripts

Use the isolated India demo company, not real opening books. Download demo logins from Data migration → India demo credentials. Record the company, application version, date, browser/device and every generated document code. Use separate maker/checker identities. Select published catalogue products with sufficient available stock for positive order scenarios; record starting quantities and balances. External emails use test inboxes deliberately configured for acceptance; automated tests never send live mail.

1. **UAT-01 Customer order and collection.** Customer signs in to storefront, searches a product, adds quantity and confirms price/GST/address. Checkout; record SO. Sales verifies the same SO internally. Warehouse reserves/picks/packs. Logistics reviews collection terms, assigns licensed driver/vehicle and route. Driver starts, checks in, attaches POD and delivered quantity. Finance verifies the resulting invoice/tax, posts receipt through another approver and allocates it. Customer sees delivery/order status. Compare stock movement, AR, bank and invoice totals; retry checkout/refresh must not duplicate.
2. **UAT-02 CRM quotation.** Executive selects assigned customer/opportunity, creates quote, requests any required margin/discount approval and revises once. Approver checks revision/history. Convert the approved quote once to SO; stale/duplicate commands must not create another order. Complete warehouse/delivery. Verify quotation and opportunity references remain traceable.
3. **UAT-03 Replenishment.** Select an item below reorder level and refresh shortage detection. Verify net demand uses available/reserved/open purchasing, not raw on-hand alone. Buyer creates PR from demand; independent manager approves. RFQ goes only to approved supplier; supplier quotes in its portal. Compare, award, approve PO, acknowledge and send ASN. Receive and inspect; rejected/hold units must stay unavailable. Put accepted units away and verify shortage closes/reduces without duplicated demand.
4. **UAT-04 Supplier settlement.** Use UAT-03 PO/GRN. Supplier submits invoice. Deliberately try excess accepted quantity/price variance; matching must hold it. Correct and rematch against actual GRN. Complete independent approval and bank voucher. Verify supplier status, payable statement, tax review and cash movement; repeated synchronize must not duplicate a posting.
5. **UAT-05 Complaint/return.** Customer selects delivered order; confirm item details appear. Submit categorized complaint with affected item/quantity and evidence. Verify authorized staff and complainant notification/tracking, assignment and SLA. Approve RMA independently, receive, inspect and disposition; approve credit before closure. Repeat separately for replacement (closure waits for delivery) and paid-invoice refund (closure waits for posted refund). Verify customer history and final closure email using the approved test inbox.
6. **UAT-06 Permissions and controls.** Customer cannot open internal records; supplier cannot read a competing offer; executive cannot approve own expense/PO/financial posting; another company cannot retrieve a known ID. Confirm duplicate reference, stale form version and insufficient stock/credit produce useful errors. Check audit changes show human-readable values and history stays immutable.
7. **UAT-07 Exceptions, reports and documents.** Trigger a safe overdue/expiry/low-stock example; verify one actionable task and appropriate inbox/escalation. Upload a versioned document, check denied download for unrelated user, then export filtered and unfiltered reports and compare source transactions. Follow KPI drill-down to the same records.

Each execution record must include: UAT ID, tester/role, company, start/end timestamp, document codes, observed vs expected quantities/tax/amounts, evidence link, pass/fail, defect ID and retest result. Preserve screenshots and sanitized logs in a restricted review location; never include passwords/tokens in the sign-off pack.

## Physical-phone acceptance

Android and iOS bundle exports verify compilation, not installation or hardware behavior. On a signed development/release build of each supported platform, record model/OS/build and test:

- Login, refresh, idle expiry, logout, wrong-account pending queue isolation and role-specific navigation.
- Offline field note/draft order/photo capture, airplane-mode queue display, app restart persistence, reconnect/retry without duplicates, changed server stock/pricing/credit and clear conflict recovery.
- GPS permissions granted/denied, stale/inaccurate/outside-radius check-in, navigation launch, camera/POD attachment and download/share permissions.
- Push delivery while foreground/background/closed where supported, notification deep link and denied notification permission.
- Driver route/POD and customer complaint tracking on the real screen, keyboard, network and hardware.

Browser viewport tests do not satisfy these items. Production SMTP delivery, native push credentials, traffic/map services and production-scale network/load tests require the corresponding configured acceptance environment and recorded evidence.

## Evidence and release gate

Verification on 24 November 2026: **278 existing backend tests plus four final new acceptance/performance cases passed** (282 distinct API cases), **81/81 browser tests passed**, **41 shared/client tests** and **five shared-component tests passed**. Workspace type checking/lint, Next.js production build and both native bundle exports passed. The first full browser run caught a reporting-fixture dependency on pricing policy; the fixture was corrected and the complete 81-case suite rerun successfully. No production business logic was changed for this correction.

The local performance fixture's 100 measured reads had endpoint p95 values of 17.58–86.99 ms and a maximum of 297.71 ms. This is a serial local regression baseline, not a capacity promise. Read-only validation of the India demo confirmed approved opening controls, stock quantities/reservations, stock-to-Finance valuation and zero trial-balance difference. Tests used the isolated database; live frontend 4000/backend 9001 remained responsive. Test servers 3005/8011 were stopped afterward.

See `UAT-SIGN-OFF.md` for the execution summary, defect register and pending approvals. Do not label Step 21 fully accepted until all critical UAT chains, required device tests and authorized sign-offs are complete. A release candidate must have no open critical/high-severity business defects, reconciled opening/current balances, a verified recovery procedure and explicit agreement for any remaining limitation.
