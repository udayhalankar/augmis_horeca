# Step 27 — Reverse Auction Evaluation, Approval & Standard PO

This step connects normally closed reverse auctions to a frozen comparison, an independently reviewed award and the existing standard Purchase Order. It reuses the common approval matrix/inbox and the ordinary acknowledgement, ASN, GRN/QC, invoice matching and payment services. No separate auction purchasing, stock or Finance ledger is introduced.

## Buyer workflow

1. Open **Supply Chain → SRM & Sourcing → Reverse auctions** at `/auctions`.
2. Create/save a draft using the published evaluation policy. The configuration states full-basket net delivered ranking excluding GST, one supplier for the whole basket, fixed delivery/payment terms, supplier-authored item prices and included charges. Configure the GST rate on included freight/other charges; product GST rates are frozen from the source at configuration/approval. The common configuration approver sees these policies before publication, and suppliers see and accept them before bidding.
3. Suppliers submit a net total for every lot plus its source-item unit prices and included freight/other charges. Quantity and UOM come from the published source. The server requires exact item coverage and reconciliation; no buyer allocates an unknown grouped-lot amount to products after bidding.
4. After normal server-authoritative closure, open **Evaluation and award** and refresh. The comparison lists current eligible suppliers, provisional final basket ranks, unit prices, lot totals, included freight/charges, GST, gross PO amount and the fixed delivery commitment. Expand each supplier's item-price details.
5. The eligible leading basket is labelled **Recommended**. Select its recommendation button, or another eligible supplier, and record the selection justification. A non-leading selection is explicitly shown for independent review; it cannot bypass supplier eligibility, fixed terms, source quantities or the published policy.
6. Submit the recommendation. This creates an immutable evaluation snapshot and a pending award in the **common approval inbox**. No PO exists yet. The snapshot retains the exact publication, accepted bid references, eligible/ineligible comparison, leader, chosen supplier and justification.
7. An authorized independent reviewer checks the comparison and reasons, then approves, rejects or returns for clarification using the common engine. Configured multilevel routes, delegation, escalation and source-version controls apply. The recommender and auction creator/owner are excluded from approval. The server repeats current supplier, competitive minimum, delivery, source quantity/UOM, warehouse and payment-term checks at final approval.
8. Final award approval atomically creates **one standard draft PO**, with accepted item prices and included charges, without re-entry. The auction becomes **Awarded** and displays the PO number. A rejected award creates no PO and allows a fresh recommendation with a new immutable evaluation.
9. Continue in **Procurement**: submit the draft PO for normal independent PO approval, then supplier acknowledgement → ASN → GRN/QC → invoice/three-way match → verified payment. Award approval does not bypass the existing PO authorization gate or send a draft PO as an approved commitment.

Local application ports remain frontend **4000**, backend **9001**. The supplier entry point is `/supplier/auctions`.

## Published commercial basis

- Supported policy: `delivered_net_full_basket_v1`. All published lots are covered; the whole basket goes to one selected eligible supplier. Independent lot clocks/ranks, split quantities and multiple-supplier allocations remain ES-034 backlog capabilities.
- Ranking uses the accepted net delivered basket including freight/other charges and excluding GST. GST and gross cost are displayed separately, so a tax difference does not silently change the published net ranking. Equal net baskets use the existing first-accepted-sequence tie rule.
- The published selection policy permits an eligible leader or an independently justified eligible alternative. Justification alone cannot validate a disqualified supplier, change a bid, adjust its price or authorize different quantities/delivery/payment terms. There is no automatic award on closing.
- Each bid preserves item unit prices to six decimal places, source quantities/UOM, rounded item net/GST, included lot charges and fixed delivery/payment terms. Product tax rates and charges tax treatment are published, not chosen after closing. Money uses Decimal and two-decimal INR rounding, consistent with the existing PO/invoice services.
- Net item values + included charges must equal each submitted lot total exactly. Freight is already included in net ranking and is not added to that ranking a second time. GST on charges is calculated once for the whole document; cumulative lot allocation ensures displayed lot tax/gross totals reconcile without a rounding discrepancy. Unsupported procurement amount limits are rejected before acceptance.
- Old publications/bids without this policy and accepted item-price evidence cannot be awarded retrospectively. The buyer must start a controlled revision, save the new rules/schedule, obtain independent configuration approval, re-invite/qualify suppliers and obtain fresh terms acceptance/bids. Earlier accepted history remains intact. Legacy bid-command retries remain compatible with their original receipts.

## Business controls and traceability

- Step 26's exclusive effective deadline and immutable bid ledger continue to prevent late bidding. Evaluation cannot open for a live, paused, cancelled or noncompetitive round. Current eligible bid suppliers must still meet the published minimum at recommendation and final approval.
- Company serialization and optimistic versions protect recommendations and approvals. There is at most one non-rejected award per auction revision. Standard PO links and the auction-award PO external key have database uniqueness controls. Retrying an approval command returns its original result; requesting ordinary PO creation against the materialized standard award returns the existing PO, including a previously cancelled one, rather than purchasing again.
- The authorized PR balance includes active POs (including drafts/pending approval) and other pending/approved auction allocations without a PO, without double-counting an allocation already represented by a PO. Quantity/UOM/source changes or consumed demand stop approval. Final approval and PO creation occur within the same transaction.
- The standard PO records auction, immutable bid, evaluation and award IDs, lot attribution and source PR line ancestry. Standard award/RFQ parentage is retained for downstream procurement. When the auction began directly from an approved PR, conversion creates a traceable closed RFQ source record; this records the auction source, rather than pretending a separate RFQ quotation competition occurred.
- A standard procurement award is materialized from the approved auction award. It has an auction-origin discriminator and cannot be withdrawn through the ordinary quotation-award cancellation path. An unfulfilled PO still uses standard PO cancellation controls. This step does not automatically reopen an approved auction allocation or generate a replacement PO after cancellation; a later controlled sourcing exception is required.
- Supplier outcomes use the shared durable in-app/email outbox, scoped to designated contacts. Selected suppliers receive their own selection outcome; others receive a generic non-selection notice. Competitor identities, prices, comparisons and internal selection reasons are not included. Actual SMTP delivery depends on the configured mail transport; queuing is not proof of external delivery.
- Permissions: `auctions.award` recommends; `auctions.award.approve` reviews through the common engine; `auctions.view` reads internal comparison/history. Buyer/auction manager can recommend; independent auction approver/procurement manager/owner authorities are still subject to exclusions and configured approval levels. Supplier accounts cannot read the internal evaluation API.

## Storage and interfaces

- `sourcing_auction_bids.breakdown`: immutable accepted commercial evidence, added without backfilling fictitious item prices into old bids.
- `sourcing_auction_evaluations`: immutable comparison/publication/selection snapshots.
- `sourcing_auction_awards`: controlled pending/approved/rejected award and unique standard PO link.
- Existing `procurement_documents`, `procurement_lines`, common approval requests/events, notices and audit records remain canonical.
- Migration: `20261125_auction_awards`, after `20261125_auction_actors`.
- `GET /api/v1/auctions/{id}/evaluation` reconciles server closure and returns the comparison/award history under company scope.
- `POST /api/v1/auctions/{id}/awards` requires an authorized recommender, current auction version, accepted bid ID, command UUID and justification.
- `auction_award` is a common approval source/type. Final approval validates and creates the PO atomically; there is no separate public final-review endpoint that bypasses the approval matrix.

Shared forms, tables and recommendation modal are used. Browser/mobile API contracts and the Next.js session proxy include the new endpoints. Native Expo award screens are not part of this step; responsive browser checks and physical-device/business acceptance remain separate evidence.

## Verification

Evidence is recorded under `artifacts/step27-*`. The focused API checks cover published breakdown/reconciliation, immutable evaluations, eligible/non-leading recommendations, self-approval, rejection, duplicate recommendations, supplier/company isolation, eligibility/quantity revalidation, real concurrent final approval retries, direct-PR conversion and grouped-product lots. The complete API chain also exercises normal PO approval, supplier acknowledgement, ASN, receiving/QC, held/corrected supplier invoice matching and verified payment.

Completed checks on 25 November 2026 (overlapping suites, not additive):

| Check | Result / evidence |
| --- | --- |
| Full backend regression | 335 passed, `artifacts/step27-all-api.log` |
| Final award API checks | 11 passed, `artifacts/step27-final-awards-api.log`; includes same/different-command concurrent approvals and grouped products, plus final commercial rounding/guard refinements |
| Production-build browser checks | 8 passed, `artifacts/step27-browser.log`; award comparison/recommendation, denied self-approval, independent approval, exact standard PO values and existing Procurement screen, supplier outcome isolation, responsive layout, plus live-bidding/configuration/procurement regressions |
| Workspace TypeScript and lint | Passed, `step27-typecheck.log`, `step27-lint.log` |
| Production web build | Passed, `step27-build.log` |
| Shared/client and component checks | 43 shared/client and 5 component checks passed, `step27-shared.log`, `step27-components.log` |
| Existing local demo buyer/supplier checks | Passed without creating auction/invitation/business records, `step27-live-buyer.log`, `step27-live-supplier.log` |
| Main migration | Applied `20261125_auction_awards`, `step27-main-migration.log`; built-in role definitions refreshed without resetting accounts/passwords |
| Encrypted backup and isolated restore | Passed at the new schema: 2 companies, 306 attachment checksums, `step27-restore.log` |

The full backend run preceded the final financial-limit/formatting refinements and additional concurrency assertions; the final 11-case award run verifies the final implementation. Tests use the separate `_test` database. Main application data remains in `horecanexa`. Pre/post migration backup evidence is in `step27-before-backup.log` / `step27-after-backup.log`; the restored post-migration backup is `var/backups/horecanexa-20261125T200205Z-13844528.nexabackup`.

The test servers on 3005/8011 were stopped after verification. The local application backend was restarted with the final code on 9001 and its health check passed; the user's frontend remains on 4000. Browser screenshots include `artifacts/step27-standard-po.png` and `artifacts/step27-evaluation-narrow.png`. Initial test-fixture price precision and source fingerprint normalization issues, and a source-file encoding build error, were corrected; the final evidence above passes.

Step 28 remains responsible for wider auction dashboards, capacity/outage acceptance and formal business UAT; passing automated tests does not constitute go-live sign-off.
