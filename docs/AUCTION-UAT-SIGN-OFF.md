# Reverse Auction UAT — Execution and Sign-off

**Status: local technical verification passed; physical-device/business acceptance NOT SIGNED.**

Business tester nominated by the user: **the user will execute all buyer, supplier and approver checks**. Devices nominated: **Android and laptop**. Use separate application identities for independent approval even when the same human performs each test role. Do not substitute automated execution for a business-user result.

## Environment and execution record

| Field | Actual value |
| --- | --- |
| Execution date / tester name | Pending user entry |
| Company | NexaHORECA India Demo — verify before testing |
| Frontend / backend | Local 4000 / 9001; record actual LAN address if used |
| Build / code snapshot | Pending user entry |
| Laptop OS / browser / version | Pending user entry |
| Android model / OS / browser | Pending user entry |
| Native Android development build/version | Pending user entry; bundle export is not installation evidence |
| Buyer account / approver account | Pending; record usernames only, no passwords |
| Supplier A / B and designated accounts | Pending; distinct approved supplier masters |
| PR / RFQ / auction / revision | Pending actual codes |
| Bid / evaluation / award / approval / PO | Pending actual codes |

## Business checks

All results below are **Not executed by business user** until the nominated tester enters actual evidence. Example amounts assume 12 units and a verified ₹9,000 net comparable baseline; use an equivalent reconciled scenario if the demo product tax differs.

| ID | Role/device and action | Expected result | Actual / evidence / result |
| --- | --- | --- | --- |
| U01 | Buyer, laptop: create auction from approved PR/RFQ, verify product/specification/quantity/UOM, delivery, payment terms, opening/closing timezone and reduction/extension/tie rules | Exact source demand; full-basket coverage and private baseline/reference/date captured; no retrospective rule change | Pending |
| U02 | Buyer submits; independent approver reviews; buyer attempts self-approval | Self-approval denied; independent approval required before publication; source/version trace preserved | Pending |
| U03 | Buyer/manager selects two approved eligible suppliers and designated contacts, qualifies technically, publishes/invites | Only valid shared supplier masters; technical evidence and invitations recorded | Pending |
| U04 | Supplier A, Android browser: open own invitation, review attachments/rules, ask pre-bid question and accept terms/confirm | Readable/usable without page overflow; consistent shared answer; recorded current revision acceptance | Pending |
| U05 | Supplier B, separate account: confirm participation; uninvolved supplier tests a copied auction/invitation URL and buyer exports | No cross-supplier or buyer-only information; denied access; no buyer baseline or competitor identity | Pending |
| U06 | Suppliers bid online; example A: 12 × ₹600 + ₹100 freight = ₹7,300; B: 12 × ₹590 + ₹110 = ₹7,190 | Explicit accepted acknowledgement with server time, own history/rank only; item/charge totals reconcile | Pending |
| U07 | Android: rotate/background/return, refresh/reconnect; test a connection drop around submission using a disposable UAT auction | Status refreshes; stale/offline new bidding blocked; explicit exact retry recovers one result, never a duplicate | Pending |
| U08 | Native Android development build: Supplier portal → My auction invitations; review/terms/confirm/bid, relaunch with uncertain submission | Same server controls; own command recovery only; no automatic offline new bids; unreadable storage blocks bidding | Pending |
| U09 | Disposable UAT auction: invalid reduction, missing lot/item, excessive precision and tie; simultaneous suppliers; extension limit and exact closing boundary | Clear rejected reasons or accepted server acknowledgement; deterministic tie/rank/close; published extension limit respected | Pending |
| U10 | Manager: pause/resume for a recorded technical reason; supplier reconnects | New bids blocked while paused; published rules preserved; authoritative remaining time/closing; event history retained | Pending |
| U11 | Close with required bid participation; buyer evaluates and selects eligible leader; test alternate eligible selection with justification | Closed bidding locked; frozen comparison has correct unit prices, freight, GST and delivery; alternate selection reason required | Pending |
| U12 | Independent award approval; refresh/retry approval and PO creation | Exactly one standard draft PO; quantity 12, unit ₹590, net ₹7,190, GST ₹1,294.20, gross ₹8,484.20 at 18%; source ancestry retained; no oversourcing | Pending |
| U13 | Buyer dashboard: blank dates, participation, evaluation/approval queues, movement and savings; open transaction | Full history when blank; actual current revision counts; ₹1,810 / 20.11% negotiated savings for this approved baseline-backed award; PO status visible | Pending |
| U14 | Download history/comparison/awards CSV and Excel; compare immutable evaluation and PO | Correct company/revisions/values and audit entries; no invented comparison or no-baseline savings; repeated header values labelled | Pending |
| U15 | Supplier outcome notices and downstream standard PO approval → acknowledgement → ASN → GRN/QC → invoice match → payment | Permitted outcome only; no competitor leak; existing procurement controls and single traceable chain | Pending |
| U16 | Negative/no-baseline scenario, insufficient participation/cancellation and supplier blocked after bidding | Negative savings shown; absent baseline not invented; unsuitable auction cannot award; eligibility rechecked | Pending |

## Technical evidence

| Check | Result / artifact |
| --- | --- |
| Full backend regression | 346 passed — `artifacts/step28-api-all.log` |
| Workspace lint / TypeScript | Passed after final changes and generated contracts — `step28-lint-final.log`, `step28-typecheck-final.log` |
| Shared/client tests | 43 passed — `step28-shared.log` |
| Shared web component tests | 5 passed — `step28-components.log` |
| Production web build | Passed — `step28-build-final.log` |
| Android JavaScript/Hermes export | Passed — `step28-mobile-android.log`; physical execution pending |
| Auction/procurement production-build browser regression | 9 passed — `step28-browser-final.log`; full award/dashboard/download scenario, narrow supplier participation, private-rank recovery, independent approval and downstream procurement |
| Authenticated auction export proxy | All six CSV/Excel paths passed — `step28-export-proxy.log` |
| Existing main demo read-only browser check | Dashboard, export permission, narrow layout and shared baseline fields passed — `step28-live-dashboard.log`; no business records created |
| Isolated worker crash/retry and populated query budget | Passed within full backend suite; local process recovery rather than production capacity certification |

## Defects and limitations

| Finding | Resolution / gate |
| --- | --- |
| Dashboard crashed when a scoped company had no CompanySettings record | Uses the existing company-day default timezone; cross-company missing-record test covered by the passing backend suite |
| Native invitation-load effect failed React lint | Deferred initial asynchronous load with cleanup; lint passed |
| Native storage error could be hidden by a later successful room poll | Separate persistent storage diagnostic; bidding stays blocked until recovery succeeds |
| Auction export succeeded in FastAPI but the web proxy attempted JSON parsing | Added authenticated binary streaming for auction CSV/Excel and report timeout; all six authenticated export paths retested successfully |
| Real Android installation/runtime, touch keyboard, lifecycle/network behaviour | Pending user device UAT; bundle export alone does not satisfy this gate |
| Production-scale bidder capacity, production database/service outage drill | Not certified by local query-budget, concurrency or worker-crash tests; agree and execute operational acceptance before go-live |
| iPhone | Not nominated/available; no iPhone acceptance recorded |

Add business defects as rows with ID, reproduction, severity, owner, fix and retest evidence. Do not sign with unresolved blocking defects.

The final clean browser run supersedes the initial stale-room test failure and the interrupted export investigation. The test now refreshes the second supplier’s authoritative room after a competing accepted bid, and both UI downloads succeed after the binary proxy correction. Main built-in role definitions were refreshed without resetting account passwords; no schema migration was needed. The local API was restarted on 9001 and health passed. Main demo checks used port 4000 without creating business records. Isolated test servers on 3005/8011 were stopped after verification. Extended scope ES-036 was appended with its prior byte prefix verified unchanged.

## Sign-off — leave unsigned until executed

| Acceptance | Name / distinct application account | Date / evidence / decision |
| --- | --- | --- |
| Buyer workflow | Pending user entry | Pending |
| Supplier participation — laptop / Android browser | Pending user entry | Pending |
| Supplier participation — native Android | Pending user entry | Pending |
| Independent approver workflow | Pending user entry | Pending |
| Finance/procurement reconciliation | Pending user entry | Pending |
| Final business UAT acceptance | Pending user entry | **NOT SIGNED** |

Passing technical checks does not mark Step 28's business acceptance exit criterion complete. Deployment and go-live remain on hold.
