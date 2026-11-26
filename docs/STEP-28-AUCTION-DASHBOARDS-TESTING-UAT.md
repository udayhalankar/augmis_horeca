# Step 28 — Reverse Auction Dashboards, Testing & UAT

The auction workspace now includes **Auction register** and **Dashboard & reports**. Open `/auctions` from **Supply Chain → SRM & Sourcing → Reverse auctions**. The register remains the default; configuration and related forms use the shared modal, field, tab and table components.

## Dashboard and reports

- Upcoming, live, paused and completed counts, with separate configuration approval, evaluation and award approval queues. An expired timestamp alone does not invent a closed auction; authoritative clock reconciliation remains visible.
- Supplier participation counts distinguish suppliers from contacts, technical qualification, recorded terms/confirmation, actual bidding suppliers, accepted bids and rejected attempts. Exact retries are not new bids.
- Accepted price movement includes server sequence/time and exact amounts. It is submission history, rather than a fabricated best-price curve; a later-ineligible supplier's accepted history is retained.
- Blank date filters return the full report. Dates filter auction opening dates in company timezone. Dashboard counts use the current revision; exports include every matching revision.
- History, frozen evaluation comparison, and award/PO traceability export to CSV and Excel. Comparison contains only actual immutable evaluation snapshots. Repeated lot/header values are explicitly labelled and must not be summed across item rows. Excel includes report metadata. Export actions are audited and require `auctions.export` in addition to buyer-view access; supplier accounts cannot use buyer reports.

## Comparable savings baseline

Configuration optionally records a private, positive INR baseline, evidence/reference and recorded date. It must cover the same full basket, quantities, delivery and commercial basis, excluding GST. It is approved and frozen with publication. The starting price is separate and is never substituted for a missing baseline. The baseline is withheld from supplier responses.

Only an independently approved award contributes negotiated savings. Calculation: published comparable baseline minus selected accepted net basket; percentage divides that difference by baseline, rounded to two decimals. Negative values remain visible. No baseline means **Not recorded**, rather than invented savings. The selected standard PO and its status are shown; negotiated award savings are not claimed as realized invoiced savings. In particular, cancelled PO status remains disclosed.

Example UAT basket: 12 units × ₹590 + ₹110 included freight = ₹7,190 net. With 18% item/charges GST, standard PO gross is ₹8,484.20. Against a verified ₹9,000 comparable baseline, negotiated savings are ₹1,810 (20.11%). A second supplier can bid 12 × ₹600 + ₹100 freight = ₹7,300. These amounts are test examples, not prepopulated business facts.

Older publications cannot acquire a retrospective baseline or new award rules. Use a controlled pre-bid revision and repeat approval, invitations, qualification/terms and bidding. Historical publications without a baseline continue to show no measured savings.

## Android supplier screen

The Expo supplier portal now has **My auction invitations**. Designated suppliers can review source specifications, shared attachments, fixed commercial/bidding rules, accept terms, confirm/decline, ask pre-bid clarifications and read shared answers. The bidding room shows server-derived countdown/status, own bid/rank, own history and explicit server acknowledgements. It submits all-lot prices and reconciled item/charge evidence to the same FastAPI service as the browser.

New bids require connectivity and a recent server response. An uncertain online submission is retained in app-private SQLite under its company/user/invitation scope and can be retried explicitly with the exact command identity, including after reconnect/relaunch. It is never sent by the offline-work queue. New submissions are blocked until that identity is reconciled; unreadable device storage blocks bidding. SQLite storage here is app-private, not represented as an encrypted database. Logout/account changes do not display another user's pending work.

The Android bundle export verifies compilation, not physical-phone operation, installation or business acceptance. The user nominated **Android and laptop**, and will execute buyer, supplier and approver UAT using separate accounts. iPhone acceptance is not recorded.

## Technical evidence and limits

Evidence is under `artifacts/step28-*`. The full backend regression passed **346 tests** (`step28-api-all.log`). This includes baseline privacy and rounding, positive/negative/no-baseline savings, report parameters/full-history scope, cross-company/supplier isolation, CSV formula neutralization, immutable event/audit records, source and quantity guards, concurrent bids/approvals, ties, reductions and extension/closing boundaries.

Actual isolated worker processes are terminated before commit and after commit/before acknowledgement. Fresh processes verify rollback or exact receipt recovery, a single accepted bid, deadline closure and rejection of new late identities. This tests application-process/transaction recovery against the separate test database; it is not a production PostgreSQL restart, regional outage or capacity certification.

A populated 26-auction dashboard query-budget test passes within 14 SQL statements and two seconds on this local environment. It does not establish production bidder capacity. Existing browser interruption/retry tests complement worker recovery. The authenticated production web proxy also passes all six CSV/Excel export paths after correcting binary-file forwarding. The final production-build browser regression passes all **9 scenarios**, including the full auction/award/PO/dashboard/download chain and downstream procurement. Workspace lint/TypeScript, 43 shared/client tests, 5 shared web component tests, production web build and Android bundle export pass. Detailed evidence is recorded in the linked [execution and sign-off record](AUCTION-UAT-SIGN-OFF.md).

## Execute your UAT

1. Keep the local application on **frontend 4000 / backend 9001**. Sign in to the separate **NexaHORECA India Demo** company. Download its existing account details through **Data migration → Download private demo login details**, using the provisioning owner's account. Creating a migration project alone does not create demo users. Keep that download private; do not attach passwords to evidence.
2. Use distinct buyer, supplier and independent approver accounts. You may operate all roles yourself in separate browser profiles/private windows, but the application must record different user identities. Check Admin roles/permissions and supplier-contact links. Two different approved suppliers must be invited, technically qualified and confirm the current terms; one supplier cannot impersonate the other. No shared owner login for approval.
3. Prepare an approved PR for a catalogued product, correct warehouse, quantities, fixed payment terms and future delivery date. Record the PR code. Use a new auction with `delivered_net_full_basket_v1` rules and an evidence-backed baseline; do not alter a live auction to fit this script.
4. Follow the laptop, Android, rejection/recovery and reconciliation checks in [AUCTION-UAT-SIGN-OFF.md](AUCTION-UAT-SIGN-OFF.md). Record actual document identifiers, expected/actual values, screenshots without credentials, device model/OS/browser, defects and results.
5. Approve the award as the independent account. Verify the existing **draft** PO, exact quantity/unit price/GST/gross, and retry returning the same PO. Continue normal PO approval, supplier acknowledgement, ASN, GRN/QC, matching and payment if accepting the downstream procurement chain. An award does not bypass normal PO authorization.
6. Complete all required checks and resolve blocking defects before signing. Deployment/go-live remain on hold.

### Reach the local app from Android

For Android **browser** UAT, use a secure browser context: this application uses browser APIs such as cryptographic command UUIDs. Plain HTTP on a laptop's LAN IP is insufficient for complete acceptance. With Android USB debugging authorized and Android platform tools available, connect the phone and run `adb reverse tcp:4000 tcp:4000`, then open `http://127.0.0.1:4000` in the phone's browser. This forwards that phone's local port to the laptop's existing frontend; match the configured `APP_ORIGIN` exactly. The web API proxy can still reach FastAPI on loopback. Only authorize your own test device. After testing, remove this forwarding with `adb reverse --remove tcp:4000`.

Alternatively, use trusted HTTPS reachable from the phone on a private network, with a certificate trusted by the phone. Match `APP_ORIGIN` to that exact HTTPS address; change only this project's frontend settings and restore the local setting afterward. Configure firewall access only for the chosen private-network port if necessary. This step has not installed certificates, opened firewall rules, connected a phone or verified physical-browser acceptance.

For the **native Android development build**, follow the repository [mobile setup](../README.md#run-the-mobile-app). Set `apps/mobile/.env.local` `EXPO_PUBLIC_API_URL=http://<laptop-LAN-IP>:9001/api/v1`, bind only this project's FastAPI to a reachable interface (`--host 0.0.0.0 --port 9001`), and allow that port only on the trusted private network as needed. Restart Expo after changes. Use `npm run dev:mobile` and a compatible native development build; a Metro bundle export is not an installable APK. No cloud build, signing or deployment has been performed by Step 28. Never put database credentials in a public mobile variable. Production/distributed builds require reachable HTTPS.

## Remaining gates

Named user execution, physical Android checks and business sign-off remain pending. Optional independent-lot modes, split awards, additional normalized contact/incident registers and production-scale capacity acceptance from ES-034 are not silently claimed complete by these dashboards. The current supported auction remains full-basket/single-supplier. ES-032 product delta, deployment and go-live are separate work.
