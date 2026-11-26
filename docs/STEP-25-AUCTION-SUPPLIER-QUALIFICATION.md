# Step 25 — Reverse Auction Supplier Qualification & Invitations

Implemented on 25 November 2026. This extends the Step 24 foundation. Deployment, go-live and the former later-enhancement milestone remain deferred. Live bidding is Step 26; no bid submission endpoint is exposed here.

## Buyer workflow

1. Open **Supply Chain → SRM & Sourcing → Reverse auctions** (`http://127.0.0.1:4000/auctions`). Create, independently approve and publish an auction using Step 24.
2. Ensure each source product has an active catalogue category/subcategory. The supplier must be active and approved, have completed onboarding and retain current onboarding validity/documents. Trusted Master approvals remain supported under the existing onboarding policy; every existing active supplier certificate is checked for expiry.
3. Link an active Supplier-role user to the canonical supplier through Procurement → Supplier logins. Invitations go to designated portal users, not arbitrary email addresses. User administration remains separate from sourcing authority.
4. Open the auction. **Supplier qualification & invitations** contains the participant table and its relevant **Invite supplier contact** button. Choose an approved supplier and a linked contact using the shared single-input search control. Sending an invitation creates a durable in-app/email notice and an initially pending technical assessment.
5. An Auction Manager, Procurement Manager or Owner selects **Review qualification**. Map every product category to an active category actually supplied by this supplier. These are separate masters: the reviewer must explicitly record the business rationale for the mapping and the technical specification assessment. Category names are not assumed to be interchangeable. Reject or request further evidence when appropriate.
6. The participant table displays revision, technical status, participation, accepted terms, invitation email submission state and live eligibility reasons. **Refresh participants** rechecks current masters and supplier access. Email `submitted` means accepted by SMTP, not proof of delivery to the inbox.
7. Questions appear in **Pre-bid clarifications**. An authorized manager publishes one common answer. Do not include supplier identities or confidential commercial information. Published answers cannot be overwritten; publish a follow-up correction. Changes to specifications, quantities or commercial rules require the Step 24 controlled revision and fresh independent approval.
8. **Withdraw invitation** records a reason and removes participation rights. The supplier receives a generic withdrawal notice. A withdrawn contact needs a new approved auction revision before being invited again.

## Supplier workflow

1. Sign in with the designated supplier login.
2. Open **My auction invitations** from the supplier portal, or visit `http://127.0.0.1:4000/supplier/auctions`.
3. Select **Review invitation**. Review source quantities/UOM, lot specifications, starting prices, delivery location/date, fixed payment/commercial terms, timezone, reduction, tie and extension rules.
4. Download explicitly shared standard attachments from **Shared attachments**. Internal/restricted documents and other suppliers’ auctions remain inaccessible. Buyers attach/share auction documents while the configuration is a draft; approval/publication freezes attachment changes.
5. Wait for technical qualification, tick **Accept current auction terms**, then select **Accept terms & confirm participation**. Acceptance stores the actor, timestamp, revision and digest of the exact approved configuration. Declining participation clears acceptance and prevents eligibility. Before opening, a qualified contact may confirm again after an earlier decline.
6. Submit pre-bid clarification questions. Private unanswered questions are visible only to their submitter and internal buyers. Published common questions/answers are available consistently to eligible contacts, including suppliers invited after an answer was published.
7. **Auction notifications** displays the contact’s own invitations, technical updates, reminders and clarification notices. No access to internal tasks or other recipients’ messages is granted.

## Controls and integration

- Invitations, technical decisions, confirmation/decline, withdrawal and clarification actions are allowed only for a scheduled publication **before its opening instant**. API comparisons use aware timestamps; interfaces display the configured IANA timezone.
- Invitations are unique by auction, revision and contact. Several designated contacts can represent a supplier; technical qualification and terms acceptance are recorded per contact. Later participation thresholds must count distinct suppliers, not contacts.
- Revision/cancellation sends sourcing notices to existing RFQ and designated auction contacts. Old invitations are retained for audit but cannot expose revised specifications, confirm participation or authorize downloads. The new revision requires fresh invitations, technical qualification and accepted terms.
- Current supplier block/activity, onboarding validity, verified compliance documents, active category coverage, contact linkage and permissions are rechecked at confirmation and in the server-side bid eligibility service. Subsequent master changes can remove readiness immediately.
- `require_bid_eligible` is the server-side integration point for Step 26, to be called inside the serialized bid transaction. It requires a qualified, invited, confirmed contact, current accepted terms and a live auction window. Step 26 must additionally implement bid validation, distinct-supplier minimum participation, bidding concurrency and lifecycle transitions. `bidding_enabled` remains false throughout Step 25.
- Category coverage and technical notes are internal. The supplier API omits buyer history, other participants, private technical evidence and internal source fingerprints. Uninvited contacts cannot fetch an auction or its attachments by guessing identifiers.
- Mutations use the existing company lock, command-id replay protection, optimistic versions, migration guard and audit history. The two new tables prohibit deletion. Auction events remain immutable.
- Invitation, qualification, confirmation, clarification and withdrawal notifications use the existing durable notification/email outbox and configured SMTP/Resend service. The work scheduler adds one deduplicated reminder per pending invitation within 24 hours of opening. Withdrawn, stale, blocked and inactive recipients are suppressed at mail delivery; sample addresses remain suppressed outside injected test transports.
- The common worker must have `WORK_SCHEDULER_ENABLED=true`. Existing mail configuration controls actual SMTP delivery. No new provider or credentials are required. No real supplier invitations were sent during development checks.

## Permissions and storage

| Action | Permission |
|---|---|
| Buyer participant/status view | `auctions.view` |
| Select supplier/contact and invite | `auctions.write` |
| Technical review, common clarification, withdrawal | `auctions.manage` |
| Supplier portal invitations/response/questions | `srm.portal` and `auctions.bid`, plus active designated supplier linkage |
| Auction attachment upload/sharing | Existing document permissions and authorized draft-auction access |

Auction Manager includes controlled document view/upload/sharing. Auction Approver includes document viewing. Neither role grants Supplier Master or user administration automatically. Supplier access remains limited to explicitly shared documents on invited current auctions.

New tables: `sourcing_auction_participants`, `sourcing_auction_questions`. Alembic head: `20261125_auction_participants`.

Internal endpoints extend `/api/v1/auctions/{id}` with participant listing/invitation, candidate/contact lookups, qualification, withdrawal and question answers. Supplier endpoints are `/api/v1/supplier/auctions`, `/notices`, `/{participant_id}`, `/{participant_id}/respond` and `/{participant_id}/questions`. The Next.js proxy allowlist includes these routes while preserving origin/session enforcement. Shared TypeScript types and generated OpenAPI definitions include the new API.

## Validation

Automated evidence is recorded under `artifacts/step25-*`. Tests cover buyer/supplier authorization, contact isolation, qualification/category checks, certificate expiry, accepted terms, stale versions, replay/duplicate handling, immutable clarification answers, reminder deduplication, SMTP transport injection, frozen attachment access, cutoff times, withdrawal and revision invalidation. Browser tests exercise the complete buyer invitation → manager qualification → supplier acceptance → question → common answer chain and a 390px viewport. Physical-phone and business-user acceptance remain separate from automated browser evidence.

Completed checks (overlapping suites; counts are not additive):

| Check | Result | Evidence |
|---|---|---|
| Full backend regression | 307 passed | `artifacts/step25-all-api.log` |
| Final auction API regression, including new pre-lock freshness test | 26 passed | `artifacts/step25-final-api.log` |
| Final production-build browser regression: invitations, foundation, approvals, procurement and shared design | 19 passed | `artifacts/step25-browser-final.log` |
| Shared utilities/client tests | 43 passed | `artifacts/step25-shared.log` |
| React component tests | 5 passed | `artifacts/step25-components.log` |
| All-workspace TypeScript and lint | Passed | `artifacts/step25-typecheck-final.log`, `artifacts/step25-lint.log` |
| Next.js production build, including supplier auction route | Passed | `artifacts/step25-build-final.log` |
| Live demo supplier portal and task-access isolation | Passed without creating invitations | `artifacts/step25-live-supplier.log` |
| Encrypted backup and isolated restore | Passed: current schema, two companies, 302 attachment checksums | `artifacts/step25-before-backup.log`, `artifacts/step25-after-backup.log`, `artifacts/step25-restore.log` |

The full backend run preceded final contact-category/freshness hardening; the final focused auction run verifies those changes and adds the stale-identity-map regression. Authorization refreshes invitation, auction revision and contact identity after company serialization, preventing a waiting request from using an earlier eligibility state. Initial browser fixture issues and a test expectation tightened by category blocking were corrected; final checks above pass.

The live schema was migrated and built-in role definitions refreshed without resetting users/passwords. Test servers on 3005/8011 were stopped; local application ports remain 4000/9001. Encrypted snapshots remain inside this project under `var/backups`; no deployment or business-user sign-off was performed.

Exit criterion: only an active designated, invited, technically qualified contact with current category/onboarding/document eligibility, confirmed participation and accepted terms for the current revision can satisfy the server bidder guard. Actual live bids remain disabled until Step 26 implements bidding and its additional market/lifecycle checks.
