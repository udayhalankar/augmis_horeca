# Step 24 — Reverse Auction Foundation & Configuration

Open **Supply Chain → SRM & Sourcing → Reverse auctions**, or `http://localhost:4000/auctions`. The shared FastAPI backend remains on port 9001. This is the first of the five reverse-auction milestones. Deployment/Production Operations, Go-Live and the earlier Later Enhancements milestone remain on hold. The original development milestone file has not been edited.

## Delivered workflow

1. An authorized buyer opens the auction table and chooses **Create auction**. Creation and editing use the shared native modal, field labels, searchable reference inputs, form actions and table components.
2. Select an approved requisition, or an available RFQ whose parent requisition is approved. If an RFQ already exists, select that RFQ. Existing active awards or parallel RFQs must be resolved first.
3. The source provides products, descriptions, exact quantities/UOM, receiving warehouse and its address. The entire source basket is covered; each source line belongs to exactly one lot. The first release does not split a requisition among parallel auction events. Product/customer/supplier masters are not copied into separate masters.
4. Create an individual lot per item, group the basket, or move items into custom lots. Enter specifications and a positive starting **net delivered lot total in INR, excluding GST and including freight/other charges**. Enter fixed commercial and payment terms, required delivery date, owner and description.
5. Enter opening/closing wall-clock times and an IANA display timezone (default `Asia/Kolkata`). The shared scheduling utility converts those times to UTC instants; it does not silently use the browser's timezone. Invalid/nonexistent/ambiguous local times are rejected. Dates are displayed in the auction timezone.
6. Configure minimum supplier participation (at least two), an amount or percentage minimum reduction, first-server-accepted tie-breaking, extension window/duration and maximum extensions. All extension fields must be zero to disable them. A reduction must be positive; amount reductions must be below each lot starting total, percentages below 100%. Extension duration must cover its trigger window.
7. **Submit for approval** freezes a submitted revision and creates a request of type **Auction configuration** in the common approval inbox. Approval matrices use module **SRM** / type `auction_configuration`; amount routing uses the sum of starting lot totals. Existing delegation, clarification, rejection, escalation and multi-level routing apply.
8. An independent approver reviews the exact revision and approves. Creator, owner, submitter and every editor of that revision are excluded from approval, even if another buyer later resaves it. Every configured approval level must finish before the auction becomes Approved. Clarifications return to the actual submitter.
9. An auction manager/publisher chooses **Publish configuration**. Publication rechecks source eligibility, source fingerprint, owner, payment terms and future schedule. It stores an immutable published snapshot and marks the auction Scheduled.

**Scheduled is configuration publication in this milestone. It does not open bidding, send new auction invitations or promise a running auction clock.** Supplier qualification/invitations and the live engine follow in the next auction milestones. The stored lifecycle includes Draft → Pending Approval → Approved → Scheduled → Live → Closed → Evaluation → Awarded, plus Cancelled and Rejected; transitions beyond Scheduled are not exposed yet.

## Revisions and cancellation

- Configuration cannot be edited while awaiting approval, approved or scheduled. SQL triggers also protect non-draft configuration and immutable submitted/approved/published snapshots and history.
- **Start revision** requires a reason, withdraws the old configuration from use, increments the revision and returns it to Draft. Previous approval no longer authorizes the revised configuration, and any pending request is superseded; a new independent approval is mandatory. Rejected configurations can also be revised.
- Source document identity cannot change on an existing auction. Create a different auction for a different PR/RFQ. A source/warehouse/product/UOM change invalidates the stored source fingerprint. Refresh source details, save the draft and obtain new approval.
- Payment-term identity, label, days and version are captured. Changed payment terms require revision and reapproval.
- Existing RFQ supplier contacts receive source-scoped revision/cancellation/publication messages through the common durable email outbox. Internal revision reasons and configuration/prices are excluded from supplier messages. These messages do not invite new suppliers or grant supplier access to internal auctions or Tasks.
- The outbox rechecks the recipient's active account and source permission before delivery. Local example-domain contacts are suppressed by the common mail service; production mail delivery still depends on configured SMTP. Tests use an injected mail transport and verify that a supplier email can be delivered while internal Tasks remains forbidden.
- Only auction managers can cancel, with a mandatory reason. Cancellation is retained and audited. Once the scheduled opening window has started, foundation revision/cancellation is blocked pending the future live-auction exception workflow.
- An active auction claims the full requisition across PR and RFQ entry points. A database unique index and company transaction lock prevent concurrent duplicate claims. Standard RFQ creation, award recommendation and source cancellation cannot bypass that claim. Cancelled/rejected auctions release it; reclaiming it checks for another active auction.
- There is no hard-delete endpoint; database retention controls cover auction records, snapshots and history. Company audit records capture before/after values, actor and request attribution.

## Permissions

| Role | Auction capability |
| --- | --- |
| Buyer | View; create/edit own or assigned drafts; submit; start authorized revisions. |
| Auction Manager (new built-in role) | View, prepare, publish approved configurations, manage revisions/cancellation. Does not approve by default. |
| Auction Approver (new built-in role) | Read configurations and independently decide assigned common-inbox requests. Does not create/publish by default. |
| Procurement Manager / Owner | Operational auction privileges, subject to independent-review and configured matrix restrictions. |
| Auditor | Read configurations, history and snapshots. |
| Supplier | Reserved `auctions.bid` capability for the bidding milestone; no internal auction read/write or internal Tasks access. |
| Account/System Administrator | No automatic auction business authority. Assign approved business roles deliberately. |

Custom roles can use `auctions.view`, `.write`, `.approve`, `.publish`, `.manage`, `.bid`. Role installation preserves existing accounts and passwords. Auction numbering uses the existing company transaction-safe sequence mechanism (`REVERSE_AUCTION`, default prefix RA).

Authorized supplier-account administrators can assign the built-in Supplier role, including its reserved bidder identity. That delegation does not grant the administrator supplier-session access or authorize arbitrary custom-role permission escalation.

## API and storage

- `GET /api/v1/auctions/catalog`, `/auctions`, `/auctions/{id}`.
- `GET /auctions/lookups/{sources|owners|terms}` supports typed search, paging and selected-record hydration within the current company.
- `GET /auctions/sources/{id}` provides eligible canonical source products and delivery details to buyers.
- `POST /auctions`, `PUT /auctions/{id}`; actions `submit`, `publish`, `revise`, `cancel` require an idempotent command ID and current version.
- Approval decisions go through `/api/v1/approvals/requests/{id}/decision`; no separate auction approval engine or bypass endpoint exists.
- The browser proxy explicitly permits these paths and retains same-origin mutation checks, HTTP-only auth cookies and backend authorization.
- New tables: `sourcing_auctions`, `sourcing_auction_snapshots`, `sourcing_auction_events`. Additive migration head: `20261124_auction_notices`, following `20261124_auction_foundation`. A source-authorized `external_recipient` flag on common notifications supports external mail without adding internal task grants.
- The OpenAPI contract and shared TypeScript auction types are available for future mobile/supplier interfaces. This milestone provides the responsive browser buyer interface; native supplier bidding screens follow with the supplier-room milestones.
- Opening migrations block auction operational commands until cutover completes.

## Verification

Commands from `services/api`:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_auctions.py tests/test_approvals.py tests/test_procurement.py tests/test_work.py -q --tb=short -p no:cacheprovider
.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider
```

Commands from the repository root, after API tests finish (the browser suite uses the same isolated test database):

```powershell
npm run test:shared
npm run typecheck
npm run lint
npm run test:e2e -- auctions.spec.ts approvals.spec.ts procurement.spec.ts design-system.spec.ts foundation.spec.ts
# Read-only smoke check against the existing local India demo:
node scripts/check-auction-local.cjs
```

Tests cover canonical PR/RFQ sourcing, idempotency, source/UOM coverage, invalid rules, tenant/role boundaries, concurrent duplicate demand, stale versions, maker-checker/multi-level decisions, clarification/rejection, immutable snapshots and SQL freeze, revisions/notification isolation, cancellation and payment-term/source drift. Browser tests exercise shared forms, publication through independent approval and narrow layouts.

Verification completed across 24–25 November 2026 using the separate `_test` database. Counts below overlap between full and focused runs; they are not additive.

| Check | Result | Local evidence |
| --- | --- | --- |
| Full backend regression run | 297 passed | `artifacts/step24-all-api.log` |
| Final focused auction suite | 18 passed, including earlier-editor exclusion, supplier provisioning and expired-schedule rejection | `artifacts/step24-auction-final.log` |
| Provisioning, masters, work and auction regression | 40 passed | `artifacts/step24-provisioning-api.log` |
| Final code/name lookup and full foundation chain API check | Passed | `artifacts/step24-lookup-api.log` |
| Final browser regression: auctions, common approvals, procurement, shared design and authentication/offline foundation | 18 passed in one run | `artifacts/step24-browser-final.log` |
| Shared utilities/client tests | 43 passed, including timezone/DST tests | `artifacts/step24-shared.log` |
| Shared React component tests | 5 passed | `artifacts/step24-components.log` |
| Workspace TypeScript and lint | Passed | `artifacts/step24-typecheck.log`, `artifacts/step24-lint.log` |
| Next.js production build, including `/auctions` | Passed with isolated output; live frontend retained | `artifacts/step24-build.log` |
| Local India demo browser smoke | Passed; no auction records created | `artifacts/step24-live-browser.log` |
| Read-only demo opening/current reconciliation | Passed; stock/reservations, valuation and trial balance reconcile | `artifacts/step24-demo-validation.json` |
| Encrypted database/upload backup and isolated restore | Passed at schema `20261124_auction_notices`, two companies and 300 attachment checksums | `artifacts/step24-before-backup.log`, `artifacts/step24-after-backup.log`, `artifacts/step24-restore.log` |

Browser testing found and verified fixes for delegated built-in Supplier role provisioning and payment-term searches by code as well as name. The auction browser test explicitly waits for the independent approval transaction to commit before reopening the buyer view. Earlier failure logs remain in the local artifacts; the final regression above is green. No known failing check remains from this implementation scope.

The test servers on 3005/8011 were stopped. Local application ports remain 4000/9001. Artifacts, screenshots and encrypted backups are local/ignored and should be shared only through an authorized review channel. Physical-device acceptance and actual supplier live-auction acceptance belong to the later auction milestones; no production go-live or business-user sign-off is inferred from these automated checks.

Exit criterion: **An authorized buyer can create an auction configuration and obtain independent approval before publication.** Later supplier invitations, live bidding, auction awards/PO conversion and auction dashboards are separate milestones.
