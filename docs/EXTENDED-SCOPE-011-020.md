# Extended scope ES-011–020 — implementation and acceptance

This batch continues ES-001–010; it does not redo those items. ES-013 and ES-014 are cross-cutting delivery controls, and ES-015–019 refine the Supply Chain structure. Business acceptance by Uday on laptop and physical Android remains separate from automated acceptance.

## Coverage

| Item | Delivered behaviour |
| --- | --- |
| ES-011 | Common process approval queues, source evidence/history, independent reviewers, version checks and clarification/reapproval; warehouse, risk and margin matrix criteria supplement company, territory, amount, percentage and role. Existing delegation/escalation remains central. Source changes invalidate the applicable context. Opening migration cutover and approved sourcing agreements also use this engine. Supplier verification, procurement and finance review remain separate specialist stages linked from the queues. |
| ES-012 | Active approved sales catalogue eligibility, configurable out-of-stock hide/show-unavailable/back-order policies, optional product overrides, stock rechecks, explicit shortage acknowledgement, canonical SO and procurement demand, waiting-order allocation and customer fulfilment visibility. |
| ES-013 | Shared 600px browser form dialogs, searchable reference inputs, table actions and tabs; typed API client, backend authorization, company/assignment isolation, canonical services and transaction-derived projections. Native screens use the shared native form/reference components and the same APIs. |
| ES-014 | Additive schema migration, dedicated India demo examples, module/service/browser checks, backup restoration and the business acceptance checklist below. No production deployment or business sign-off is implied. |
| ES-015–019 | Supply Chain presents peer **SRM & Sourcing**, **Purchasing / P2P**, Warehouse and Logistics functions. SRM owns qualification, invitations, negotiations, auctions and approved sources; Purchasing owns PR, PO and the receiving/matching handoffs. Approved repeat sources allow an approved PR to produce a standard PO without inventing an RFQ/award. Finance still owns financial posting and settlement authority. Sourcing and Purchasing dashboards show distinct queues; linked progress retains source agreements as well as existing PR/PO/GRN/invoice/payment documents. |
| ES-020 | Explicit nearby external OSM business discovery in authorized territory areas, selected map centre, bounded radius and establishment category. Provider results include available name/address/phone/location, provenance, freshness and possible existing CRM/customer matches. Restricted assignment matches reveal a warning and owner, not the record details. Results do not create CRM masters. |

The authoritative scope register remains [NEXA-HORECA-EXTENDED-SCOPE.md](../assets/NEXA-HORECA-EXTENDED-SCOPE.md). Previous delivery evidence remains in [ES-001–005](EXTENDED-SCOPE-001-005.md) and [ES-006–010](EXTENDED-SCOPE-006-010.md).

## Where to use it

Use the application at `http://127.0.0.1:4000`. The FastAPI service uses port `9001`.

### Process approvals

1. Open **Approvals → Process approvals**. Filter by process, search a reference and open its evidence. Specialist queues link to their own controlled source review.
2. Open **Approval matrix** to configure the module/type, role levels, amount/percentage, company/territory, warehouse, risk and margin restrictions. Missing margin evidence does not satisfy a margin-bounded matrix.
3. Submit a source transaction using its normal workflow. Its maker cannot independently approve it. Reviewers may approve, reject or return for clarification. A material source-context change requires fresh applicable approval.
4. Inspect the request history, current level, eligible approvers and due/escalation details. Submission and review transitions use the existing permission-aware in-app/email outbox. Actual external mail still depends on configured delivery and eligible recipients.

The common inbox does not bypass supplier document/finance verification, three-way matching, stock controls or finance specialist authority.

### Approved repeat purchasing

1. Open **Supply Chain → SRM & Sourcing → Approved sources** (`/procurement/sourcing?section=agreements`).
2. Select **Create source agreement**. Select the approved supplier, canonical stock product, warehouse and payment term. Enter dates, fixed price per **base UOM**, tax, authorized maximum **base quantity** and commercial evidence.
3. A different authorized reviewer approves the source in the common approval centre.
4. Independently approve a single-product requisition for the same product/site, then choose **Create PO from approved PR** on the approved source. The PR must be unclaimed by an RFQ, PO or active auction. The whole PR must fit the remaining authorized quantity and source dates.
5. Submit and independently approve the resulting standard draft PO. Continue through the existing supplier acknowledgement, ASN, receiving/QC/putaway, supplier invoice, three-way matching and payment workflows.

Call-off commands are serialized and idempotent; non-cancelled POs consume the agreement ceiling. A rejected/cancelled PO is not an active source commitment. Immutable commercial terms require a new independently approved source to change them. Authorized withdrawal with a reason is available through `POST /api/v1/srm/agreements/{id}/withdraw` with `command_id`, `version`, `note`; it blocks future use without deleting existing POs. This initial agreement model supports one canonical stock product and one complete single-product PR per call-off. Multi-product framework contracts, split call-offs and non-stock/service source agreements are not represented as supported workflows.

### Catalogue and waiting orders

1. Open **Customer Commerce → Store settings**. Under fulfilment, configure eligible active warehouses and the default out-of-stock policy: **hide**, **show unavailable**, or **allow backorder**. Public exact quantities are optional and disabled by default.
2. Product Master → Commerce policy can inherit the store setting or override it. An optional lead-time estimate does not promise a dispatch date.
3. At checkout, pricing, eligibility, stock, site and credit are checked again on the server. A stale quote cannot silently change the customer's commercial/fulfilment agreement. A shortage requires explicit consent.
4. Checkout creates the existing Sales Order; shortage demand feeds the existing warehouse/replenishment path. A back-order flag never fabricates stock or bypasses credit checks.
5. Warehouse → **Waiting orders**: choose a fulfilment warehouse and run controlled allocation. Only a whole order with complete usable stock and valid credit can reserve. Confirmation time and stable ID determine priority among eligible complete orders; earlier incomplete/credit-held orders can remain waiting.
6. Authorized Sales staff can update or clear the dispatch estimate through **Waiting orders → Update dispatch estimate**, with a reason and current version. It is customer-visible and triggers configured notifications.
7. Customers see ordered, allocated and waiting quantities in My Orders, and receive the configured permission-scoped status notices. Before allocation/dispatch, eligible own storefront orders can be cancelled in the browser with a reason; existing financial reversal controls still apply.

The selected fulfilment policy is **wait for the complete order at one eligible warehouse**. Partial stock in separate warehouses is not added together into an unsupported promise. Physical usable free stock excludes blocked/hold/QC/damaged locations and existing reservations. Confirmed waiting storefront commitments also reduce further storefront promises before asynchronous reservation completes. Stock remains authoritative in WMS; no separate storefront stock ledger or order database is introduced. Online payment capture, split shipping and promised replenishment dates are not introduced by this batch.

### Nearby business discovery

1. CRM manager: open **Sales CRM → Discover nearby businesses → Discovery settings**.
2. Select an authorized territory and confirm its business-area centre using the shared map picker. Configure the permitted area/radius and modest search-radius limit. Review the provider usage policy, acknowledge it and enable discovery for the company.
3. Allocate the territory to the sales executive through the existing territory allocation workflow.
4. Executive: choose an assigned territory, explicitly select a public business-area map centre, radius and category, then press **Discover businesses**. Opening the screen does not capture GPS or run a search.
5. Inspect external results and possible exact-name, similar-name or phone matches before visiting or creating a master through the approved CRM workflow. Missing phone/email/provider coverage is not proof that the establishment does not exist.

This batch does **not** implement ES-021 map-to-prospect creation, a sales-potential forecast, bulk directory harvesting, automatic traffic-aware routing or Google Places coverage. Discovery does not change the separate GPS attendance/visit-proof rules.

## Provider operation

Discovery uses Overpass, separately from explicit address geocoding. Nominatim is not used to harvest nearby establishments. Defaults are in `.env.example`; no secret API key is required for the configured public OSM service:

```dotenv
MAPS_DISCOVERY_ENABLED=true
MAPS_DISCOVERY_URL=https://overpass-api.de/api/interpreter
```

Global enablement does not enable any company automatically. Company policy requires confirmed allowed areas and provider-policy acknowledgement. The demonstration policy is intentionally configured but disabled until reviewed. The adapter enforces HTTPS, a shared database-backed rate gate, caching, bounded time/response size and a daily application budget. Current bounds are a maximum 3km search radius, up to 100 returned establishments, a 15-minute cache, at least 10 seconds between uncached queries, and application-wide daily allowances of 100 queries, 20MB and 300 seconds. Manager settings may narrow the radius. These application bounds do not grant provider entitlement or guarantee availability. Errors and exhaustion are visible; there is no automatic retry/endpoint rotation to evade limits.

See the [OpenStreetMap Overpass documentation](https://wiki.openstreetmap.org/wiki/Overpass_API) and [configured provider](https://overpass-api.de/). Visible OpenStreetMap/ODbL attribution and source timestamps remain in results. Address selection/tile policies and explicit-GPS safeguards are documented in ES-006–010. Use appropriate dedicated hosting for sustained volume or availability requirements. Automated tests mock external discovery/geocoding/tile traffic.

## Database and demo

Migration `20261127_es11_20` adds store/product/order fulfilment metadata, approved source agreements and company discovery policy. Existing Product, Customer, Supplier, stock ledger, PR, PO and Finance remain canonical. PostgreSQL `horecanexa` is the application database; `horecanexa_step1_test` remains isolated test data.

The resumable demo extension is `python -m app.operations.demo_extensions` from `services/api` using the project virtual environment. It explicitly refuses any company other than the existing **NexaHORECA India Demo** and retains the 100 customers, 200 SKUs and the existing supplier master (20 records including onboarding scenarios). It adds a Supply Chain leadership login, a separate customer login, five illustrative capacity states, an assigned-area discovery configuration, independently approved/pending source examples, a standard approved-source PR/PO and a waiting storefront-order example. Capacity examples relocate existing demo stock, rather than adding fictitious opening value. Credentials remain in the existing protected demo-login download and ignored local private-login file; do not commit or email that file indiscriminately.

## Verification and business acceptance

Evidence is recorded under ignored `artifacts/`.

| Check | Evidence / result |
| --- | --- |
| Broad backend regression | `es11-20-final-backend.log`: 86 passed |
| Latest stock, WMS and operational regression | `es11-20-latest-backend.log`: 37 passed |
| Final new workflow tests, including dispatch-estimate changes | `es11-20-final-workflows.log`: 11 passed |
| Shared/component suites | `es11-20-shared.log`, `es11-20-components.log`: no failures |
| Browser acceptance | `es11-20-browser-acceptance.log`: 10 passed; catalogue/source reruns in `es11-20-browser-fixes.log`: 2 passed; corrected final dispatch/cancellation check in `es11-20-browser-dispatch-final.log`: 1 passed. All 12 distinct scenarios have passing evidence. |
| TypeScript / lint | `es11-20-verified-typecheck.log`; direct full-source ESLint in `es11-20-web-lint.log` and `es11-20-mobile-lint.log`: passed |
| Production web build / Android bundle | `es11-20-verified-build.log`; Android export evidence is `es11-20-verified-android-export.log` |
| Live port-4000 demo | `es11-20-live-browser.json`: 10 API/screens, no page errors; no business command or external provider search |
| Demo reconciliation | `es11-20-demo-reconciliation.json`: 100 customers, 200 products, 20 suppliers; zero ledger discrepancies/unbalanced journals |
| Before/after encrypted restore | `es11-20-pre-restore.log`, `es11-20-post-restore.log`: two companies and 320 attachment checksums; final schema `20261127_es11_20` |

The first browser run's scenarios passed but server teardown stalled; a later complete run identified a catalogue proxy timeout and an omitted required customer reference in the new test, both followed by targeted verification. The documented previous-batch Expo dependency advisories remain maintenance work; no unrelated forced package upgrade was introduced. Backend fixtures and browser fixtures use the test database, never the application data. Browser narrow-screen checks and Android bundle exports are not physical-device acceptance.

Uday should complete these checks before sign-off:

- Laptop: approve a source using an independent login, create a standard PO from an approved PR, and follow acknowledgement → GRN → invoice match → payment. Verify remaining source quantity, duplicate retries and linked progress.
- Approval matrix: test warehouse/risk/margin restrictions, multi-level reviewers, clarification, delegation and escalation with the intended business roles. Verify actual email recipients/delivery in the configured environment.
- Store: test each unavailable-stock policy, consent, a changed quote, a held-credit order, full-stock allocation and eligible customer cancellation. Reconcile stock reservations and procurement demand with the source modules.
- Leadership: compare SRM & Sourcing, Purchasing, Warehouse, Logistics and common Supply Chain projections to source transactions; confirm external supplier and Finance boundaries.
- Discovery: review the provider policy before enablement, test assigned/unassigned areas, duplicates, empty/limited results, throttling and provider outage handling. Do not treat community POI coverage as a comprehensive restaurant directory.
- Physical Android: test the shared map renderer, reference selection, discovery, source/call-off forms, waiting-order allocation and back-order consent, including reconnection and keyboard/modal usability. Then record business acceptance and any defects.

Production deployment, Android installed-device verification and named business sign-off remain pending until explicitly executed; they are not inferred from passing automated checks.
