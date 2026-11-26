# Step 26 — Reverse Auction Live Bidding & Controls

Implemented on 25 November 2026. Supplier qualification remains Step 25. Evaluation, commercial award/PO integration and auction analytics/UAT remain subsequent auction milestones. A bidding rank or a normally closed round is not an award. Deployment/go-live remain on hold; ES-032's product-field delta remains deferred until Reverse Auctions are completed.

## Buyer and supplier entry points

- Buyer: **Supply Chain → SRM & Sourcing → Reverse auctions** (`http://127.0.0.1:4000/auctions`), open the auction, then **Buyer live console**.
- Supplier: **My auction invitations** (`http://127.0.0.1:4000/supplier/auctions`), open the designated invitation, then **Supplier bidding room**.
- The supplier room shows server status/countdown, the supplier's own current lot prices and basket total, provisional rank, own immutable accepted history and explicit server acknowledgements. It never returns competitor identities, offers, prices or contact details.
- The buyer console shows eligible distinct suppliers versus the configured minimum, participation/qualification, latest supplier offers/ranks, accepted bid history, reductions from the starting basket and live-control history. Supplier and internal APIs have separate permission and ownership checks.
- Existing shared forms, tables, labels, modal controls and responsive layouts are reused. The TypeScript contracts also support other clients; this step provides responsive browser screens, not a separate native Expo bidding screen.

## Publication and bid rules

Three fixed policies are now captured in each newly saved configuration, shown before submission/approval and bound into the supplier's accepted terms digest:

| Policy | Value / meaning |
|---|---|
| `bid_coverage` | `all_lots`: each submission must quote every published lot exactly once |
| `reduction_basis` | `own_previous_lot_bid`: improve each own previous lot amount, or that lot's starting price on the first bid |
| `interruption_policy` | `pause_remaining_time`: an authorized technical pause freezes remaining duration; resumption restores that duration |

Amounts are positive **INR net delivered lot totals**, excluding GST and including freight/other charges, on the fixed approved payment terms. They are not per-unit prices. Currency conversion or commercial changes during bidding are not provided.

The configured minimum reduction applies to every lot in the full basket, either an absolute INR reduction or a percentage of that supplier's own previous amount. Percentage ceilings are rounded down to valid paise; prices with more than two decimal places, scientific notation, separators, non-finite or non-positive values are rejected. Supplier discounts do not modify the shared commercial terms. Own-bid reduction avoids exposing the competitor's leading price through a rank-only API.

Supplier ranking uses the latest accepted complete-basket total per **canonical supplier**, across its designated contacts. Ties use the first server-accepted bid sequence at that total. Multiple contacts do not multiply a supplier's participation count. Eligibility is rechecked; an ineligible offer remains in immutable history but is excluded from current eligible standings. All ranks are provisional pending subsequent buyer evaluation.

Old published configurations lacking these policies are blocked with `rules_revision_required`. They are not silently migrated into new bidding terms. The authorized buyer/manager must start a controlled revision, save the new configuration/schedule, obtain independent approval, publish, re-invite/re-qualify and collect fresh terms acceptance. A manager can start that legacy-rule revision even if the old opening time passed; previously accepted bids cannot be erased by this path.

## Server clock, opening and closing

- PostgreSQL `clock_timestamp()` is authoritative. Bid time is sampled after acquiring the company transaction lock and again after eligibility/price validation. Neither a client timestamp nor the request's arrival before a queued lock is sufficient to accept a late bid.
- A scheduled supported round opens automatically at/after its published opening instant only if the configured minimum number of **distinct invited, qualified, confirmed, terms-accepted, currently eligible suppliers** exists. If not, it closes with `insufficient_participation`; late confirmations do not silently reopen it.
- During live bidding, loss of the required eligible supplier count pauses the round with `insufficient_eligibility`. An authorized manager must restore eligibility and resume, or cancel. No bidding is accepted while paused.
- At the effective deadline, closing occurs under the same serialization as bids. A bid at or after the deadline is rejected. A bid that waited behind another transaction until after the deadline is also rejected.
- Normal completion requires accepted offers from the minimum number of distinct currently eligible suppliers. Otherwise closing records `insufficient_bids`. No automatic winner, award, PO or payment is created.
- An insufficient-participation/bids round can enter a new controlled configuration revision with fresh approval and invitations/acceptance. Old bids remain attached to their original revision; they are not carried forward as new bids.
- The dedicated clock worker runs every two seconds when `AUCTION_SCHEDULER_ENABLED=true` (default). Room reads and bid/control commands also advance due transitions, so a worker delay cannot allow late bids. The worker closes even when no browser is connected and skips a company already locked by another transaction. Automatic clock work is suppressed during opening-data migration.

## Automatic extensions

Any accepted bid within the published extension window, including its inclusive boundary, adds the published extension duration to the **existing effective deadline**, up to the configured maximum extension count. Rejected bids, duplicate retries and polling never extend a round. An exact-deadline bid cannot revive or extend a closed round.

Accepted-bid acknowledgements and subsequent room snapshots return the new effective close and extension count. Suppliers see the deadline through their own rooms without receiving competitors' bids. The original approved configuration and snapshots remain frozen; operational deadlines are stored separately on the round.

Configuration validation requires the required delivery date to accommodate the full published extension budget. Resuming a long technical pause is blocked if the restored time plus remaining extension budget would exceed that approved delivery date; cancel and obtain a new approved schedule instead.

## Technical interruption and cancellation

Users with `auctions.manage` can pause, resume or cancel from the buyer console, with an operational reason and current revision/sequence. Backend permission, state and concurrency checks apply. A technical pause retains all accepted offers and remaining duration. Resume checks minimum eligibility again, sets the deadline from server time plus frozen duration and notifies participants of the new deadline. These controls do not edit specifications, prices or qualification decisions.

Cancellation is irreversible for the round; accepted bids/acknowledgements remain retained and it cannot produce an award. Control actions and automatic transitions appear in auction history, with generic participant notices through the existing in-app/email outbox. Private buyer reasons and competitor identities are not copied into supplier notices. Existing configuration cancellation also respects live-round state.

For a server/database outage, clients mark their data stale and stop new submissions. On recovery, the server applies the effective deadline; it never backdates a bid or automatically grants unpublished extra time. A pause must have been committed before closure to preserve remaining duration. Completed/cancelled rounds are not retrospectively resumed. Subsequent exception/evaluation procedures must retain the history.

## Retries, reconnection and stale state

1. Each supplier bid has a command UUID and exact body, including revision and observed room sequence. The browser retains a pending submission in local storage scoped to the authenticated user and invitation **before** transmitting it.
2. One serialized transaction validates eligibility, sequence, lot coverage, precision/reduction and final server time; inserts the immutable bid if accepted; applies an extension if due; and stores an immutable accepted/rejected acknowledgement. Expected business rejections include a code, human-readable message and server timestamp.
3. Same-identity retries with the same UUID/body return the original acknowledgement, including the original accepted timestamp, even after the round closes. A reused UUID with changed data is rejected. A simultaneous bidder using an older sequence gets `stale_room` and must refresh/review before a new submission.
4. If the network response is lost, the UI displays **Submission awaiting acknowledgement**. **Retry pending submission** sends exactly the same stored UUID/body; it does not create a second bid. This recovery also works after page reload. Successful acknowledgement clears the pending record. Final authorization/revision withdrawal still limits access to any receipt.
5. There is no automatic/offline bid queue and no automatic repricing/resubmission. The offline event immediately disables new bids, and the submit handler checks connectivity again. Reconnection refreshes status/rank/deadline; an uncertain bid still requires explicit recovery.
6. Rooms poll every 1.5 seconds and refresh on focus/online. Failed reads or a snapshot older than five seconds mark ranking stale and disable new bidding/controls. The countdown advances from a server snapshot with a monotonic browser timer, not device wall-clock settings. Display time is informative; server admission remains authoritative.

Malformed request envelopes/authorization failures retain the normal API 422/401/403/404 responses. Parseable business bid attempts receive the explicit accepted/rejected acknowledgement. Rejected bids never enter the accepted history. A stale or delayed acknowledgement's rank is labelled as rank at acknowledgement; current rank comes from a fresh room snapshot.

## Storage, API and boundaries

New tables:

- `sourcing_auction_rounds`: revision-scoped runtime phase, sequence, effective close, extension count, paused duration and terminal outcome.
- `sourcing_auction_bids`: immutable accepted supplier/actor, lot totals, basket total, server timestamp and sequence.
- `sourcing_auction_bid_attempts`: immutable command identity, request fingerprint and original acknowledgement, including expected rejections.

Alembic head: `20261125_auction_actors`. Accepted bids and acknowledgements prohibit database updates/deletes; all new tables retain audit/no-delete triggers. Automatic clock events have a null human actor and display as System auction clock; accepted bids and user controls retain the authenticated actor. Company-level row locking serializes bid, control, closure and master changes through existing controlled services. Bid commands use their dedicated short transaction rather than running unrelated Finance synchronization on each bid.

| Endpoint | Authority |
|---|---|
| `GET /api/v1/auctions/{auction_id}/live` | `auctions.view`, own company |
| `POST /api/v1/auctions/{auction_id}/control` | `auctions.manage`, own company, valid current revision/sequence |
| `GET /api/v1/supplier/auctions/{participant_id}/room` | `srm.portal` + `auctions.bid`, active designated contact and current non-withdrawn invitation |
| `POST /api/v1/supplier/auctions/{participant_id}/bids` | Same contact authority plus full current bid eligibility/state checks |

The Next.js session proxy allowlist, generated OpenAPI and shared TypeScript types include these endpoints. Frontend button visibility is not authorization. Source-document permissions, onboarding/certificate expiry, catalogue activity/category coverage and terms acceptance remain enforced by the existing canonical services. Auction rules/terms changes require a controlled approved revision.

## Verification

Evidence is stored locally under `artifacts/step26-*`. Backend checks include exact deadline boundaries, absolute/percentage reduction, paise precision, ties/rank privacy, lot coverage, insufficient suppliers/bids, runtime eligibility loss, extensions and their maximum, immutable accepted/acknowledgement history, technical pause/resume/cancellation, recovery of acknowledgements after close, legacy-rule blocking and controlled insufficient-round revisions. Real separate-session races test simultaneous suppliers, simultaneous retries of one command and a bid blocked on a company lock until after closing. A worker test verifies closure without a connected browser and deduplication of terminal events.

Browser acceptance exercises the buyer/supplier chain, lost response after server acceptance, pending recovery after reload, private rank updates, wrong device wall clock, offline/reconnection controls, buyer pause/resume/cancellation and a 390px layout. Automated browser evidence is separate from physical-phone and business-user sign-off.

Verification on 25 November 2026:

| Check | Result / evidence |
|---|---|
| Full backend regression | 325 passed (`step26-all-api.log`), before final audit/revision hardening |
| Final focused auction regression | 46 passed (`step26-final-api.log`), including the actor migration and controlled withdrawal/cancellation |
| Final legacy-rule submission guard | 1 passed (`step26-legacy-final.log`), after the final guard change; overlaps the focused suite |
| Live bidding browser acceptance | 1 passed (`step26-browser-live-retry.log`) |
| Related browser regression | 19 passed (`step26-browser-regression.log`) |
| Final browser check against latest backend | 3 passed (`step26-browser-final.log`): live room, configuration/approval/revision and permission enforcement; overlaps the preceding browser runs |
| TypeScript, lint, production web build | Passed (`step26-typecheck.log`, `step26-lint.log`, `step26-build.log`) |
| Shared and component checks | 43 shared checks and 5 component checks passed |
| Main database backup restore | Isolated restore at `20261125_auction_actors`; 2 companies and 304 attachment checksums verified (`step26-restore.log`) |

Backend/browser fixtures run only against the separate test database. The application remains on `horecanexa`, with the frontend on port 4000 and backend on port 9001. Read-only checks confirmed existing demo buyer/supplier entry points; no sample production auctions were created. The encrypted post-migration backup is `var/backups/horecanexa-20261125T191642Z-1360513c.nexabackup`.

The separately managed test API/web servers on ports 8011/3005 were stopped after verification. The application API was restarted with the final code and its health check passed.
