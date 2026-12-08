# RECLAIM Marketplace — Implementation Roadmap (Website + Android + iOS)
India-first | v1.0 | 31 October 2026

## Executive scope
RECLAIM: India-first five-vertical trusted services marketplace. This is an implementation roadmap, not an approved financial/legal feasibility report. Relative weeks assume one dedicated lean cross-functional build team: technical lead; backend engineer; web engineer; mobile engineer; designer/QA/DevOps as shared contractors. Total ~32–40+ weeks for controlled release, with parallel work; one-person build would take substantially longer. Critical gates: approved financial partner capability, appropriate regulated/professional eligibility, privacy and safety readiness, and three-platform acceptance. The goal is ONE design system, ONE shared business-rule layer and ONE backend, with suitable web and native presentation adapters.

## Non-negotiable engineering principles
- **Single visual source of truth:** All palette, sizes, responsive rules, text styles and semantic status colours come from versioned design tokens.
- **No page-local UI implementations:** Page modules may declare route metadata and compose components; they may not introduce local styles or reimplement form, table, tab, modal or button logic.
- **Shared domain logic:** One contract, validation schema, permission service and business state machine for all clients.
- **Accessible icon interactions:** Desktop icons have tooltip text, keyboard focus and accessible names; mobile has visible labels/action sheet entries rather than hover-only explanations.
- **Consistent responsive behavior:** Website opens create/view/edit in accessible modals; mobile uses bottom sheets for short actions and full-screen forms for long or multi-step tasks.
- **No silent privilege escalation:** Backend authorization governs every action even if UI controls are hidden or shown.
- **No irreversible money change from UI:** Financial state changes always require authoritative server checks and payment partner confirmations.

## Release gates and high-level schedule
| Gate | Stage | Target | Release criterion |
|---|---|---|---|
| G0 | Discovery and compliance feasibility | Weeks 1–3 | Proceed only if partner-supported custody and legal boundaries are achievable |
| G1 | Reusable platform framework | Weeks 2–7 | No page-level styling or duplicated business rules; three-platform demo passes |
| G2 | Accounts, masters and onboarding | Weeks 6–12 | Admin-approved provider + OTP-verified requester complete onboarding |
| G3 | Case marketplace and bidding | Weeks 10–18 | Case can progress from draft to accepted proposal on web and mobile |
| G4 | Payments and execution | Weeks 15–24 | Test settlement/reconciliation passes without platform custody of funds |
| G5 | Trust and operations | Weeks 19–28 | Fraud, support and disputed-case drills pass |
| G6 | Cross-platform release readiness | Weeks 24–34 | High-priority UAT, release and privacy checks pass |
| G7 | Controlled pilot and expansion | Weeks 32–40+ | Pilot unit economics, provider quality and complaint thresholds approved |

## Detailed implementation steps
### Step 1 — PLATFORM FOUNDATION + APPSHELL + REUSABLE COMPONENT FRAMEWORK
**When:** W2–W7 | **Owner:** Technical lead / design lead | **Depends on:** G0 architecture decisions
- **1A Repository and delivery architecture.** Monorepo: apps/web (Next.js), apps/mobile (React Native), services/api (FastAPI), packages/contracts, domain, api-client, design-tokens, ui-web, ui-native, forms, tables, workflows and validation. One API contract; independent deployments.
- **1B Central visual design tokens.** Controlled colours, typography, spacing, radii, density, elevation, motion, icon sizes, breakpoints and semantic statuses. No hard-coded palette values in business pages.
- **1C AppShell and navigation masters.** Desktop left navigation + sticky topbar + breadcrumb + optional horizontal tab groups; mobile bottom navigation + stack routes + context actions. Central menu registry, permissions and feature flags.
- **1D Reusable presentation components.** Button/IconButton/Tooltip, TabBar, DataTable, Pagination, SearchFilter, KPI Card, Chart Wrapper, Stepper, Modal, Drawer, BottomSheet, ActionSheet, Badge, MapPicker, FileUploader, OTPInput, Timeline, EmptyState, ErrorState, Skeleton and Toast.
- **1E Reusable functional components.** FormRenderer, TableRenderer, WorkflowRenderer, ApprovalPanel, DocumentViewer, PaymentSummary, AuditTrail, LocationSelector and ConfirmationDialog; domain logic lives in shared services, not pages.
- **1F Declarative metadata framework.** ScreenConfig, FormSchema, TableSchema, TabSchema, ActionSchema, PermissionSchema, ValidationSchema and WorkflowSchema; page files contain route config, composition and data bindings only.
- **1G Platform behavior adapters.** Web create/view/edit forms in accessible modals; mobile simple actions in bottom sheets, long forms on full screens. Shared labels, actions and validation; distinct native wrappers.
- **1H Backend and database scaffold.** FastAPI, PostgreSQL + PostGIS, SQLAlchemy/Alembic, Redis, secure object storage, background job queue, event/outbox processing, health endpoints, OpenAPI generation.
- **1I Quality governance.** Storybook/component catalogue and mobile gallery; lint rules prohibiting page-local CSS and direct business API calls; visual-regression tests, unit/component tests and responsive snapshots.
- **1J Cross-platform proof.** Create one sample Case List, Case Form, Case Detail, Modal/Sheet, tabbed view and permission-gated action on web/Android/iOS using shared design rules.
**Exit criterion:** Approved framework renders the same screen contract consistently on web, Android and iOS; no duplicated validation, status logic, or page-specific CSS.

### Step 2 — SERVICE CATALOGUE, LOCATION AND CONFIGURATION MASTERS
**When:** W6–W9 | **Owner:** Product / backend | **Depends on:** Step 1
- **2.1 Service vertical master.** Five verticals: Business Recovery, Unclaimed Assets, Forgotten Business Funds, Returnable Asset Recovery, Trusted Local & Intercity Assistance.
- **2.2 Service taxonomy.** Subcategory, task subtype, risk tier, jurisdiction, allowed professional types, mandatory evidence, price type, eligibility rules and supported settlement model.
- **2.3 Geography master.** India state/UT, district, city, PIN/postal code, metro area, provider coverage radius, accepted neighbourhood and serviceable city flags.
- **2.4 Status and workflow masters.** Controlled case statuses, milestones, proposal states, user/provider verification states, settlement states, dispute reasons and SLA timers.
- **2.5 Charge and subscription masters.** Posting-fee policy, engagement/unlock fee, commission bands, verification fees, subscriptions, cancellation fees, refund rules, applicable taxes.
- **2.6 Document templates and numbering.** Case IDs, proposals, agreements, invoices, receipts, provider numbers, document types and expiry/retention definitions.
- **2.7 Configuration permissions.** Admin-editable masters with maker-checker and published-version history; changes must not retroactively change funded contracts.
**Exit criterion:** Every feature reads central masters; no hard-coded category lists, fees, cities, statuses or permissions in pages.

### Step 3 — PUBLIC WEBSITE, ACQUISITION AND CONVERSION
**When:** W7–W11 | **Owner:** Web / product | **Depends on:** Step 1, 2
- **3.1 Public marketing pages.** Home, categories, How It Works, Trust & Safety, Pricing, Provider Join, Corporate Services, FAQ, Contact, Legal Policies.
- **3.2 Destination landing pages.** Category and city-specific pages with truthful service coverage and human-readable case examples.
- **3.3 Entry actions.** Post a Requirement, Find Local Help, Join as Provider, Login; clear requester/provider routes.
- **3.4 Trust communication.** Explain masking, onboarding checks, milestone funding, no guarantee of recovery, and permitted service boundaries.
- **3.5 Web performance.** SEO metadata, analytics consent, accessible navigation, page performance, support contact and account-deletion path.
**Exit criterion:** Visitors can reach an appropriate registration flow in ≤3 intentional actions and understand how fees and checks work.

### Step 4 — IDENTITY, LOGIN, EMAIL AND MOBILE OTP
**When:** W6–W11 | **Owner:** Backend / security | **Depends on:** Step 1
- **4.1 Identity lifecycle.** Signup, email confirmation, mobile OTP, login, recovery, sessions, logout from all devices and device change review.
- **4.2 OTP design.** SMS gateway integration; 5–10 minute expiry (configurable), attempt limits, resend cooling period, velocity controls, purpose-bound OTP tokens and fraud monitoring.
- **4.3 India messaging compliance.** Configure approved sender headers, transactional templates and applicable TRAI DLT onboarding with messaging provider.
- **4.4 Mobile hardening.** Require step-up OTP for bank changes, high-value release instructions, new devices and sensitive role actions; phishing-resistant MFA for admins.
- **4.5 RBAC/ABAC authorization.** Tenant IDs, organisation membership, per-case access, user permissions and resource ownership enforced on backend plus frontend visibility.
- **4.6 Session controls.** Short-lived access tokens, rotating refresh tokens, revocation, login audit, security alerts and rate limiting.
- **4.7 Account deletion/privacy.** Manage user-data requests, deletion/retention exceptions and clear privacy disclosures across web/Android/iOS.
**Exit criterion:** Unverified mobile numbers cannot activate accounts; back-end rejects unauthorised access irrespective of UI state.

### Step 5 — REQUESTER REGISTRATION — CORPORATE / NON-CORPORATE
**When:** W8–W12 | **Owner:** Product / backend / frontend | **Depends on:** Steps 2, 4
- **5.1 Registration branch.** Requester selects Corporate or Non-corporate (Individual); distinct data-collection and validation schemas.
- **5.2 Corporate profile.** Legal name, business category, incorporation proof as needed, PAN/GST where relevant, authorised signatory, billing address, branch and finance contacts.
- **5.3 Non-corporate profile.** Name, verified phone, email, city, correspondence address only when needed, and relationship to assisted beneficiary.
- **5.4 Authority and consent.** Requester attests to ownership/representation of case, permissions to share evidence and beneficiary consent where applicable.
- **5.5 Business verification.** Risk-based corporate KYB; verify identifiers and ownership through approved channels, not simply uploaded screenshots.
- **5.6 Account centre.** Profile, saved locations, drafts, identity status, tax details, notification preferences, privacy and support.
**Exit criterion:** Both registration types can create a permitted draft after OTP; higher-risk cases require additional verified authority before publication.

### Step 6 — PROVIDER REGISTRATION, VETTING AND ADMIN APPROVAL
**When:** W8–W14 | **Owner:** Trust & safety / onboarding | **Depends on:** Steps 2, 4
- **6.1 Provider legal identity.** Individual professional vs registered company; name, registration, PAN/GST where relevant, trade address, verified phone/email, payout-account ownership.
- **6.2 Provider capabilities.** Service categories, credentials/licenses where applicable, spoken languages, local cities, radius, availability, experience and fee preferences.
- **6.3 Trust evidence.** Bank confirmation, business references, insurance where appropriate, background checks proportionate to work, professional credential expiry.
- **6.4 Declaration and restrictions.** No harassment, forged documents, collection of principal funds, illegal entry, impersonation or unauthorised legal/clinical work.
- **6.5 Review workflow.** Submitted → Identity Check → Document Check → Risk Review → Clarification → Approved / Rejected / Suspended; each reviewer action audited.
- **6.6 Portal admin console.** Queue, duplicate detection, provider dossier, checklist, request more information, approve/reject with reason, re-verify and suspend.
- **6.7 Access gate.** Only Approved/Active providers may see eligible cases or receive engagement funding; suspension immediately blocks new bids and may freeze payout by partner rules.
- **6.8 Differentiated verification.** Basic for document errands, enhanced for person accompaniment and sensitive family services; high-risk services excluded from automatic approval.
**Exit criterion:** A provider cannot bid before admin approval, bank verification and mandatory checks; every approval is attributable to an administrator.

### Step 7 — PROVIDER ORGANISATION, FIVE SUB-USERS AND INVITATIONS
**When:** W10–W14 | **Owner:** Backend / access management | **Depends on:** Steps 4, 6
- **7.1 Seat allocation.** Provider owner account plus up to FIVE invited sub-users by default; display seat use and capacity. Limit configurable by admin/plan; no silent overage.
- **7.2 User roles.** Provider Owner, Case Manager, Field Agent, Finance User and Read-only Viewer; optional custom roles from permission templates.
- **7.3 Invite via email.** Owner enters email, name/role, case/category/location permissions; system sends expiring signed invitation; accept only after verified email and mobile OTP.
- **7.4 Fine-grained permission selection.** Create bid, view cases, edit assigned work, upload documents, approve internal submissions, see finances, manage users, change bank details.
- **7.5 Least-privilege defaults.** Finance cannot see confidential beneficiary records unless assigned; field agents cannot control payout settings; owner cannot bypass platform-approved category scope.
- **7.6 Administration.** Resend/revoke invite, suspend/reinstate member, rotate role, offboard user, seat vacancy and audit member changes.
- **7.7 API enforcement.** Every user, invited team member and organisation has independent audit identity and all object queries filter by organisation, assignment and permission.
**Exit criterion:** Invite → email acceptance → mobile OTP → role assignment → scoped access works; sixth invite is blocked when all five sub-user seats are occupied.

### Step 8 — MAPS, GPS-TO-CITY, SERVICE COVERAGE AND LOCAL MATCHING
**When:** W9–W14 | **Owner:** Mobile / web / geo engineer | **Depends on:** Steps 1, 2, 4
- **8.1 Permission-first location.** Prompt only when user taps Detect My Location; foreground location only by default. Always allow manual city search and correction.
- **8.2 Reverse geocoding.** Coordinates → locality/city/district/state via map provider, map Pin/Places autocomplete; distinguish detected location from user-entered service city.
- **8.3 Normalised city.** Map provider Place ID / city master ID; do not store raw free-text city as sole matching key; support ambiguity and boundary overrides.
- **8.4 Service geography.** Requester City A, job City B, travel start/destination and optional route; one assignment may include multiple stop locations.
- **8.5 Provider coverage.** Home city, service radii, multiple approved cities, travel willing/not willing, arrival availability; admin-managed coverage map.
- **8.6 On-task verification.** Explicit check-in consent; location/time confidence + OTP/photo evidence (where appropriate); GPS alone does not prove attendance or legitimacy.
- **8.7 Privacy.** Only share necessary approximate location before engagement; exact addresses revealed on authorised assignment; location retention time bounded.
- **8.8 Cost control.** Map API budget, request quotas, caching consistent with licence, restricted mobile/web API keys and usage monitoring.
**Exit criterion:** User can pick City B with GPS denied, or detect their current city and correct it; provider search uses normalised city IDs and verified coverage.

### Step 9 — CASE CREATION ENGINE — ALL FIVE VERTICALS
**When:** W10–W17 | **Owner:** Product / case engineering | **Depends on:** Steps 1, 2, 5, 8
- **9.1 Common intake wizard.** Requester type, category, city, title, description, preferred outcome, visibility, budget, dates, documents, declaration and preview.
- **9.2 Business Recovery.** Creditor/debtor identities, overdue amount/days, invoice list, payment history, disputed items and requested commercial assistance.
- **9.3 Unclaimed Assets.** Institution, asset type, claimant relationship, entitlement documents and sensitive-data minimisation.
- **9.4 Forgotten Funds.** Deposits, retentions, credits, refunds, contract references and reconciliation periods.
- **9.5 Returnable Assets.** Asset ownership, item identifiers, permitted location, authorised pickup conditions, inspection and receipt milestones.
- **9.6 Local Assistance.** City A/B, local visit/escort/handover mode, adult beneficiary consent, travel plan, emergency contact, check-in/out and safety tier.
- **9.7 Draft and publish.** Save drafts, attachments, field validation, masked public summary, duplicate warning and triage before Publish.
- **9.8 Case registry.** Search, filter, sort, status counts, map/list view, owner and history using common TableRenderer and status master.
**Exit criterion:** All five categories create versioned records through one Case Service and schema renderer, while sensitive fields remain hidden in open listings.

### Step 10 — ELIGIBILITY, SAFETY TRIAGE AND SERVICE BOUNDARIES
**When:** W10–W17 | **Owner:** Trust & safety / legal | **Depends on:** Steps 2, 9
- **10.1 Service risk taxonomy.** Low: ordinary commercial liaison/document errand; medium: property/asset visits; high: medical accompaniment, beneficiaries with vulnerabilities, legal disputes, significant assets.
- **10.2 Blocked services.** No unlicensed medical care, emergency transport, coercive debt collection, unlawful entry, unlawful asset seizure or open-market child escort.
- **10.3 Manual gate.** High-risk requests routed to authorised providers/specialist review; do not publish by default.
- **10.4 Legal professional channel.** Keep advocate matchmaking/fees outside open bidding until counsel signs off a compliant arrangement under professional-conduct rules.
- **10.5 Proof of authority.** Check claim ownership, POA/authorised signatory, beneficiary consent and right to collect/inspect property before release of precise details.
- **10.6 Emergency pathway.** Direct emergencies to appropriate authorities/services; never imply an ordinary helper is a medical or emergency responder.
**Exit criterion:** Unsafe or unverified work cannot reach live bidding; decisions and appeals are logged.

### Step 11 — PROVIDER DISCOVERY, MATCHING AND MARKETPLACE
**When:** W13–W18 | **Owner:** Matching team | **Depends on:** Steps 6, 7, 8, 9, 10
- **11.1 Matching rules.** Service vertical, expertise, approved status, city, radius, availability, SLA, risk tier, language and capacity.
- **11.2 Provider marketplace.** Masked case cards, filters, saved searches, eligibility reason, interested/not interested and permission-scoped access.
- **11.3 Notification targeting.** Qualified providers notified only about eligible and correctly located cases; deduplicated, rate limited.
- **11.4 Fair ranking.** Verified outcomes, response time, category suitability, disputes and recent activity; no fabricated rankings or pay-to-win trust ratings.
- **11.5 Confidentiality.** No debtor name, full beneficiary identity, exact address, contact details or original documents in public bid view.
- **11.6 Anti-circumvention.** Masked pre-assignment messaging, reporting, contact-pattern flags and clear platform terms.
**Exit criterion:** Eligible Delhi provider sees suitable Delhi cases; unverified or unrelated provider never receives private cases.

### Step 12 — PROPOSALS, COMPARISON, COUNTEROFFERS AND AWARD
**When:** W14–W19 | **Owner:** Marketplace team | **Depends on:** Steps 9, 11
- **12.1 Structured proposal.** Fixed fee, milestone schedule, additional expenses, estimated dates, exclusions, capped success-based charges and cancellation terms.
- **12.2 Offer actions.** Submit, edit before cutoff, withdraw, ask clarification, counteroffer, approve/reject.
- **12.3 Comparison view.** Use master DataTable/ComparisonCard: price, quality score, location, expected SLA, scope, verified outcomes, obligations.
- **12.4 Conflicts.** Provider conflict-of-interest declaration and case acceptance before proposed engagement.
- **12.5 Commercial freeze.** Accepted proposal becomes immutable Agreement Version 1; amendments require mutual consent and funding recalculation.
- **12.6 No unsupported legal fee models.** Do not use success-fee or competitive advocate bid flows without appropriate review.
**Exit criterion:** Requester can compare at least three demo proposals, counteroffer, and award one; all versions survive in audit history.

### Step 13 — ENGAGEMENT CONTRACTS, IDENTITY UNLOCK AND DOCUMENT RIGHTS
**When:** W16–W20 | **Owner:** Legal product / backend | **Depends on:** Steps 11, 12, 14
- **13.1 Engagement agreement.** Parties, scope, jurisdiction, confidentiality, deliverables, reporting, termination, refund and dispute clauses.
- **13.2 Digital acceptance.** Both parties accept immutable version, effective time and consent receipt; e-sign integration where appropriate.
- **13.3 Identity disclosure gate.** Reveal verified provider contact to requester and required requester details to assigned provider only after cleared service funding and trust checks.
- **13.4 Record access.** Documents have audience scope (private/admin/shared-after-funding/public-safe); no unrestricted sharing at listing stage.
- **13.5 Multi-provider engagements.** Optional independent sub-engagements with scope/permissions and separately funded milestones.
- **13.6 Change management.** Scope amendment creates new approval, new fee schedule and auditable state transition.
**Exit criterion:** An unfunded proposal never exposes restricted contact details; funded/approved engagement unlocks precisely the agreed information.

### Step 14 — PAYMENT, PARTNER-BACKED ESCROW, REFUNDS AND PAYOUTS
**When:** W14–W25 | **Owner:** Payments lead / compliance | **Depends on:** Payment provider eligibility signed off at G0
- **14.1 Fund segregation.** Underlying debtor/asset recovery proceeds ordinarily go directly to rightful owner; only service fees/approved expenses enter the engagement payment flow.
- **14.2 Partner selection.** Due diligence of licensed payment aggregator / bank arrangement; validate whether milestone holding, partial refunds, long duration, multi-beneficiary and conditional payouts are actually supported.
- **14.3 Checkout.** UPI, cards, netbanking and other eligible methods, amount breakdown (provider fee, platform fee, permitted taxes/expenses), payment method fallback.
- **14.4 Funding state machine.** Created → Payment Pending → Authorised/Captured → Partner Confirmed → Funded → Allocated → Partially Settled → Settled / Refund Pending / Refunded / Disputed.
- **14.5 Idempotent webhooks.** Webhook signature verification, replay defense, reconciliation, idempotency key, ordered event processing and timeouts.
- **14.6 Payout eligibility.** Only approved work and no active hold; provider-bank verification; maker-checker for exceptional releases and reconciliation discrepancy queue.
- **14.7 Refunds/chargebacks.** Refund rules per cancelled milestone, failed service, dispute, chargeback and payment-provider time restrictions.
- **14.8 Commercial tax handling.** Fee invoice/receipt, GST applicability, platform commission invoices, contractor payment tax review and financial audit.
- **14.9 No phantom escrow.** Use label Escrow only if legally/contractually appropriate; else label Secured Service Payment with exact provider protections described.
- **14.10 Finance proof.** Daily three-way reconciliation: case ledger, payment provider and bank/partner settlement report.
**Exit criterion:** Sandbox and legally approved production pilot complete fund → milestone approval → permitted payout/refund; zero unreconciled monetary events.

### Step 15 — WORK EXECUTION, ASSIGNMENT OPERATIONS AND GEO CHECK-IN
**When:** W18–W24 | **Owner:** Case operations | **Depends on:** Steps 13, 14
- **15.1 Case workspace.** Agreed tasks, milestones, assignees, due dates, documents, messages, issues, SLA and activity timeline.
- **15.2 Provider user assignments.** Owner assigns eligible work to individual invited employees; cannot send to user lacking category/case permission.
- **15.3 Local assistance.** Scheduled arrival, check-in, beneficiary confirmation, progress updates, travel stages, delivery/handover OTP and verified closure.
- **15.4 Business recovery.** Contact logs, reconciliation notes, follow-up schedules, payment commitments and documented evidence; no cash/debtor fund collection.
- **15.5 Asset recovery.** Proof of ownership, condition photos, authorised release/collection, chain-of-custody and recipient handover.
- **15.6 Operational exceptions.** Delay, unable to contact, unsafe condition, reschedule, no-show, early termination and escalation.
- **15.7 Offline mobile resilience.** Queue non-financial draft notes/media when offline; require server confirmation for money or critical state transitions.
**Exit criterion:** Assigned provider staff can evidence permitted work; check-in/handover and SLA histories persist without exposing sensitive data to unrelated users.

### Step 16 — DOCUMENT MANAGEMENT AND VERIFIABLE EVIDENCE
**When:** W16–W23 | **Owner:** Documents / security | **Depends on:** Steps 1, 9, 15
- **16.1 Unified attachment API.** Upload, virus scanning, file-type/size validation, storage encryption, signed downloads and expiry of access URLs.
- **16.2 Document taxonomy.** Identity, authority, invoice, contract, bank confirmation, appointment, visit photo, handover receipt, settlement agreement and service completion.
- **16.3 Version and integrity.** Uploader, timestamp, case, milestone, document version, hash and read/download history.
- **16.4 Redaction.** Sensitive ID/contact masking in provider listings and exports; controlled evidence access after funding.
- **16.5 Retention controls.** Category-specific retention and privacy deletion processes, legal hold and restricted admin access.
- **16.6 Mobile capture.** Camera, gallery, scan, image compression, retry and uploads that work within approved permissions.
**Exit criterion:** Each milestone evidence file has integrity metadata and permissions; unauthorised cross-tenant download is blocked.

### Step 17 — MILESTONE SUBMISSION, APPROVAL AND RELEASE REQUESTS
**When:** W19–W25 | **Owner:** Workflows / payments | **Depends on:** Steps 14, 15, 16
- **17.1 Milestone types.** Preparation, site visit, document submission, follow-up, authorised handover, case resolution and agreed final deliverable.
- **17.2 Submit for review.** Provider attaches required evidence, commentary and expense receipts; becomes immutable pending decision.
- **17.3 Requester action.** Approve, reject with structured reason, ask clarification or raise dispute within contractual review time.
- **17.4 Approval control.** Backend enforces role, state, amount, evidence and partner eligibility; no simple client-side approve flag triggers funds.
- **17.5 Release instructions.** Approved → Payout Pending → Partner Accepted → Settled, with definitive partner reference and reconciliation.
- **17.6 Overdue and nonresponse.** Reminder, contractual review clock, escalation and mediated dispute path; no blanket auto-release by default.
- **17.7 Closure.** Case outcome separate from service payment status: Fully Recovered, Partially Recovered, Unrecovered, Assisted, Delivered, Cancelled etc.
**Exit criterion:** Complete sample contract with multiple payments; reject/dispute path does not release contested money.

### Step 18 — MESSAGING, NOTIFICATIONS AND ASSIGNMENT COMMUNICATION
**When:** W16–W23 | **Owner:** Platform services | **Depends on:** Steps 4, 9, 13
- **18.1 Case-based messaging.** Requester ↔ provider and internal provider team; authorisation and encrypted storage, attachments and abuse report.
- **18.2 Pre-funding mask.** Contact-detail detection and masked chat before assignment; platform administrators can audit with lawful purpose.
- **18.3 Notification service.** Events → in-app, email, SMS and mobile push templates; delivery receipts and retry queues.
- **18.4 Transactional events.** Invitation, OTP, provider approved, bid received, funding requested, payment confirmed, milestone submitted, approval requested, payout sent and incident raised.
- **18.5 User controls.** Preference centre for non-essential notifications, language, quiet hours; never opt-out critical security and receipt messages.
- **18.6 Reminder engine.** Scheduled reminder, escalation, no-response queue and notification deduplication.
**Exit criterion:** Invitations and payment status alerts deliver through configured providers with recorded failures and retries.

### Step 19 — FRAUD DETECTION, QUALITY CONTROL AND PROVIDER WATCHLIST
**When:** W17–W28 | **Owner:** Trust & safety / risk | **Depends on:** Steps 4, 6, 9, 14
- **19.1 Risk event bus.** Account creation, repeated OTP failures, multiple accounts, device/location anomalies, bid collusion, suspicious refunds, bank changes and abusive messages.
- **19.2 Scoring and decisions.** Configurable weighted rules with reason codes, low/medium/high risk and human review; never label a provider fraudulent solely on opaque scoring.
- **19.3 Verification consistency.** Document and bank ownership mismatch, registration conflicts, unusual activity across related accounts, expired credentials.
- **19.4 Case fraud.** Fake claims, missing authority, third-party document leakage, identity disclosure evasion, provider/customer collusion and fabricated completion proofs.
- **19.5 Geo fraud.** Impossible travel, repeated GPS coordinates, location tampering indicator, unexpected check-ins; require second evidence rather than treating GPS as definitive.
- **19.6 Payment fraud.** Refund abuse, payout destination switches, many failed funding attempts, split payments and mismatched accounts.
- **19.7 Risk queue and intervention.** Request additional proof, temporary restriction, pause new bids, escalate to senior reviewer and partner-directed payout hold where permitted.
- **19.8 Appeal and audit.** Provider notice, manual investigation, documented outcome, appeal and false-positive monitoring.
- **19.9 High-trust safeguarding.** Extra provider vetting and incident escalation for adults needing assistance; medical/emergency/child-escort categories blocked until dedicated approval.
**Exit criterion:** Simulated fraud scenarios create a review case with evidence; a reviewer can act, overturn and log final outcome.

### Step 20 — DISPUTES, CANCELLATIONS, CLAIMS AND ESCALATIONS
**When:** W20–W27 | **Owner:** Risk / support / payments | **Depends on:** Steps 14, 15, 17, 19
- **20.1 Dispute types.** Non-delivery, partial service, unsupported expenses, incorrect evidence, late attendance, misconduct and payment/refund disagreement.
- **20.2 Intake and evidence.** Structured claim, counterstatement, case timeline, access permissions and decision deadline.
- **20.3 Freeze handling.** Contested funds subject to partner controls, uncontested milestone amounts released if permitted.
- **20.4 Review ladder.** Customer support → operations reviewer → independent senior reviewer / external resolution where contract requires.
- **20.5 Resolution outcomes.** Corrective work, revised milestone, partial payment, refund, closure, provider sanction or referral to competent authority.
- **20.6 Appeal, audit and recurrence.** Recorded basis, maker-checker for sensitive outcomes, appeal, recurring complaint score and fraud linkage.
**Exit criterion:** Requester and provider can raise/respond to dispute, with case activity and payment state consistent throughout.

### Step 21 — REVENUE, SUBSCRIPTIONS, BILLING AND PROVIDER PAYOUT REPORTS
**When:** W20–W27 | **Owner:** Finance / backend | **Depends on:** Steps 2, 14, 17
- **21.1 Revenue models.** Per-assignment commission, booking/unlock fee, provider Pro plan, enterprise request volume, verification and eligible value-add services.
- **21.2 Monetisation ledger.** Revenue recognition events, taxes/credits, coupons, refunded fees and fee calculation snapshots.
- **21.3 Subscription engine.** Plan, effective dates, included cities/seats, usage and renewal; must honour initial five invited sub-user limit unless admin changes plan.
- **21.4 Customer billing.** Payment history, invoices/receipts, funding commitments, tax details and refund status.
- **21.5 Provider finance.** Balance of completed work, pending partner settlements, fees deducted, tax documents and bank verification status.
- **21.6 Admin finance.** Commission revenue, MRR, payout liability reports, settlement exceptions, reconciliation dashboard and tax export.
**Exit criterion:** All invoices and platform revenue trace to a funding/settlement event; calculations use shared pricing service.

### Step 22 — QUALITY SCORES, RATINGS AND REPUTATION
**When:** W22–W28 | **Owner:** Trust & product | **Depends on:** Steps 15, 17, 19
- **22.1 Verified reputation.** Platform-confirmed cases resolved, sums demonstrably recovered, on-time rate, completion time, category and period.
- **22.2 Separated claims.** Provider-declared experience appears separately from platform-verified metrics.
- **22.3 Ratings moderation.** Verified transaction reviews, abuse detection, factual dispute channel and no purchase of trust badges.
- **22.4 Quality thresholds.** Complaints, cancellations, unresolved incidents, false evidence, re-verification schedule and category-specific permissions.
- **22.5 Provider improvement.** Actionable provider dashboard with SLA, decline reasons, rating trends and compliance expiring documents.
**Exit criterion:** Public provider metrics do not include self-reported amounts as verified; challenged reviews follow controlled process.

### Step 23 — REQUESTER, PROVIDER AND ADMIN DASHBOARDS
**When:** W16–W27 | **Owner:** Web/mobile UX / analytics | **Depends on:** Steps 1, 9, 14, 17
- **23.1 Requester control tower.** Open cases, proposal inbox, funding required, pending approvals, outstanding tasks, service spend and recovered amounts.
- **23.2 Provider control tower.** Matched opportunities, submitted bids, win rate, active engagements, due milestones, evidence pending, settled earnings and reputation.
- **23.3 Admin control tower.** KYC backlog, risk cases, matching failures, funds reconciliation, disputes, delays, category/city utilization, platform revenue.
- **23.4 Shared widgets.** KPI cards, amount formatting, data tables, status chips, time series and click-through using central component registry.
- **23.5 Role and device layouts.** Desktop prioritises dense tables and side panels; native app prioritises action queues, cards, search and bottom navigation; same data definitions.
- **23.6 No hard-coded metrics.** Every count and money value derived from authorised API query or aggregate materialization.
**Exit criterion:** Clicking a KPI navigates to corresponding filtered records; values agree with ledger and role scopes.

### Step 24 — ADMIN PORTAL, MASTER DATA AND APPROVAL ENGINE
**When:** W19–W28 | **Owner:** Platform operations / backend | **Depends on:** Steps 2, 4, 6, 14, 19
- **24.1 Admin role hierarchy.** Super Admin, Provider Verification, Trust & Safety, Case Moderator, Finance & Payout, Dispute Officer, Support and Read-only Auditor.
- **24.2 Approval centre.** Reusable Approvals Inbox for onboarding, category unlock, refunds, risky payout, provider reinstatement and case exception.
- **24.3 Master data console.** Categories, city coverage, risk tiers, fees, statuses, workflow versions, OTP templates and notification templates.
- **24.4 Marketplace operations.** Case moderation, provider/category/area matching controls, suspicious bidding, support tickets and SLA escalation.
- **24.5 Funds operations.** Payment webhook exceptions, settlement reports, refunds, disputes, reconciliations and partner incident escalation.
- **24.6 Role/admin oversight.** Four-eye controls for critical money/configuration events; admin actions logged with reason and before/after values.
- **24.7 Data export controls.** Report-level permissions, PII masking, export rate limits and export audit entries.
**Exit criterion:** Admin processes provider approval, case publication, disputed service and payment exception entirely through common approval/workflow services.

### Step 25 — REPORTING, ANALYTICS AND BUSINESS OPERATIONS
**When:** W22–W30 | **Owner:** Analytics / business | **Depends on:** Steps 21, 23, 24
- **25.1 Operational reporting.** Case funnel by city/category, lead time, provider fulfilment, time-to-first-bid, assignment conversion and cancellation rates.
- **25.2 Financial reporting.** Gross service value (GSV), platform revenue, net refunds, payment success, payout exceptions and unit economics.
- **25.3 Trust reporting.** Verification time, fraud queue, upheld complaints, disputes per 100 completions and provider re-verification.
- **25.4 Geo reporting.** Coverage gaps, unserved requests, radius/service heatmaps and city expansion decisions.
- **25.5 Export and schedule.** Role-scoped CSV/Excel and scheduled summary email; privacy-aware aggregation and row-level limits.
- **25.6 Event instrumentation.** Case created, published, bid received, funded, check-in, milestone approved, paid, disputed and closed.
**Exit criterion:** No manual hard-coded totals; core KPIs reconcile against authoritative case and payment states.

### Step 26 — AUDIT, PRIVACY, SECURITY, RETENTION AND RESILIENCE
**When:** W2–W34 continuous | **Owner:** Security / engineering | **Depends on:** All steps
- **26.1 Unified audit engine.** Actor, role, org, case, event, before/after, time, request ID, IP/device context, approval reason and tamper-evident storage.
- **26.2 Tenant and document isolation.** Backend RLS or strict tenant scoping, row/object access policies, signed storage URLs and test coverage.
- **26.3 Privacy by design.** Purpose limitation, just-in-time consent, privacy notices, location retention, document minimisation and user requests under the Indian DPDP framework.
- **26.4 Security engineering.** OWASP testing, encryption in transit/at rest, secrets manager, dependency and container scanning, penetration test.
- **26.5 Backup and recovery.** Encrypted backups, restore drills, point-in-time recovery where feasible, disaster runbook and incident response.
- **26.6 App store privacy readiness.** In-app account deletion path, data safety disclosures, location-purpose explanations, permission prompts and legal policies.
- **26.7 Operational observability.** Structured logs, tracing, exception alerting, metrics, error budget and production monitoring.
- **26.8 No financial state edits.** Money/status updates only through approved backend workflows, immutable ledger and reconciliation—not manual table manipulation.
**Exit criterion:** Security/UAT suite passes, restoration tested and all high-severity defects closed before pilot.

### Step 27 — ANDROID AND iOS NATIVE APP DELIVERY
**When:** W7–W34 parallel | **Owner:** Mobile engineer | **Depends on:** Step 1 app shell, common services
- **27.1 Native project setup.** React Native/Expo (or bare RN if selected SDK requires it), TypeScript, Android/iOS build pipeline, app identifiers, environments and push setup.
- **27.2 Shared UI contracts.** Native implementation of FormRenderer, Table/Card List, ActionSheet, BottomSheet, OTP, Camera/FilePicker, Maps, Timeline and Payment checkout wrappers from Step 1.
- **27.3 Requester journeys.** Signup, detect/select city, post case, offers, fund, chat, approvals, support and rate provider.
- **27.4 Provider journeys.** OTP sign-in, invited team access, nearby opportunity search, bid, assigned work, check-in, document capture, milestone submit, earnings.
- **27.5 Safe mobile behaviors.** Foreground location only initially, consented camera/uploads, permissions alternative, secure token storage and biometric unlock optional.
- **27.6 Release engineering.** Internal Android testing, iOS TestFlight, versioned API compatibility, symbol upload/crash reports, store screenshots and support URLs.
- **27.7 Deferred features.** Continuous background journey tracking, child transport, in-app medical services and offline financial approvals are outside MVP until specialised review.
**Exit criterion:** Same core requester/provider flows pass on Android/iOS devices using live test API; store policy requirements met.

### Step 28 — INTEGRATION TESTS, UAT, PERFORMANCE AND SAFETY DRILLS
**When:** W23–W35 | **Owner:** QA lead / product / security | **Depends on:** Steps 1–27
- **28.1 Unit, contract and migration tests.** Shared business service unit tests, OpenAPI contract validation, database migrations and rollback.
- **28.2 Cross-platform integration.** Browser matrix, Android device matrix, iOS supported version matrix, responsive/accessibility/visual regression.
- **28.3 Critical transaction chain.** Corporate registration → posting → approved provider bid → award → fund → identity unlock → evidence → approval → partner payout → closure.
- **28.4 Local assistance chain.** City B match → safe provider → check-in → handover OTP → requester confirmation → milestone release.
- **28.5 Adversarial tests.** Sixth provider invite blocked, expired OTP, forged webhook, cross-tenant access, disallowed high-risk service, duplicate payout and lost network.
- **28.6 Reconciliation/load tests.** Concurrency, payment retries, SLA queues, media storage, latency, peak notifications and reprocessing of outbox.
- **28.7 Sign-off.** Business owner, finance/payment partner, trust & safety, security and mobile store-readiness approval.
**Exit criterion:** All release-blocking test chains pass, risk/financial issues resolved and signed UAT report accepted.

### Step 29 — DEPLOYMENT, OBSERVABILITY AND MOBILE STORE RELEASE
**When:** W28–W38 | **Owner:** DevOps / mobile / product | **Depends on:** Steps 26, 28
- **29.1 Environment setup.** Development, staging/UAT and production with separate keys, storage, databases and messaging gateways.
- **29.2 CI/CD.** Automated lint, unit tests, design snapshots, security scan, DB migrations, web deployment, Android AAB and iOS IPA builds.
- **29.3 Production controls.** HTTPS, WAF, rate limits, API monitoring, error tracking, alert ownership and controlled release toggles.
- **29.4 Web/PWA.** Domain, CDN, cache policy, SEO, public site and role portal availability; no test credentials or PII in demo.
- **29.5 Android and iOS.** Google Play and App Store listing, privacy declarations, permissions, age ratings, account deletion, beta review and staged rollout.
- **29.6 Operations.** Runbooks, support training, incident contacts, payment partner escalations, data restore and release rollback.
- **29.7 Post-release monitoring.** Crash-free sessions, OTP delivery, payment success, signup conversion, complaints and service completion funnel.
**Exit criterion:** Production deploy and staged mobile rollout possible with recovery, rollback and on-call ownership.

### Step 30 — PILOT, GO-LIVE, HYPERCARE AND CITY-BY-CITY EXPANSION
**When:** W32–W40+ | **Owner:** Founder / operations | **Depends on:** Steps 28, 29
- **30.1 Initial service selection.** Pilot lower-risk commercial follow-up, document errands, property inspections and verified business assistance in limited cities.
- **30.2 Provider supply.** Onboard/verify a small active supply in chosen cities before paid customer acquisition.
- **30.3 Requester cohorts.** Corporate MSMEs and selected non-corporate users; staff-supported onboarding to study conversion friction.
- **30.4 Controlled transactions.** Cap assignment values and volumes, review first cases manually, reconcile every payment and record user feedback.
- **30.5 Trust feedback.** No-show incidents, complaint rate, safety incidents, fake listings, dispute response and refund turnaround.
- **30.6 Business metrics.** Time to first eligible bid, funding conversion, average revenue per completed assignment, acquisition cost and repeat-rate.
- **30.7 Go/no-go gates.** Do not expand to sensitive travel/medical assistance until special partner vetting, consent, insurance and emergency arrangements are approved.
- **30.8 Scale playbook.** Enter new city only when supply, compliance, support, pricing and fraud thresholds are satisfied.
**Exit criterion:** Operating pilot proves repeatable, safe fulfilment and accurate payment handling; expansion approved using measured KPI thresholds.


## UI component contracts
- **Core AppShell:** AppShell, SideNav, TopNav, MobileTabs, Breadcrumbs, HeaderActions, RoleSwitcher, TabBar, PageTitle
- **Data and navigation:** DataTable, TableToolbar, SearchInput, FilterBuilder, ColumnChooser, Pagination, ExportMenu, EntityLink
- **Forms:** FormRenderer, Field, FormSection, FieldArray, StepWizard, ValidationSummary, FileInput, OTPInput, AddressPicker, MapPicker
- **Actions:** IconButton, Button, ActionMenu, Tooltip, ConfirmDialog, Modal, Drawer, BottomSheet, ActionSheet
- **Status and operations:** StatusChip, Timeline, ApprovalWidget, MilestoneStepper, AuditHistory, TaskCard, CaseSummary
- **Finance and evidence:** PaymentBreakdown, FundingStatus, PayoutCard, ReceiptViewer, DocumentViewer, EvidenceUploader
- **Feedback/visualisation:** KPI, Chart, EmptyState, Skeleton, Toast, ErrorBoundary, PermissionGate, RiskIndicator

## Role access matrix
- **Requester—Corporate (Company representative):** Draft/post case, fund, review offers, approve work, manage billing and users if delegated
- **Requester—Non-corporate (Individual requester):** Post personal case, give consent, fund, review and close own assignments
- **Provider Owner (Approved provider primary account):** Manage profile, max 5 invited users, bids, bank profile (step-up OTP), work and earnings
- **Provider Case Manager (Invited member):** Bid/assign/manage permitted cases; no provider bank settings by default
- **Provider Field Agent (Invited member):** See assigned work, check-in, capture evidence, submit work only
- **Provider Finance (Invited member):** View invoices and payout reports; no beneficiary documents by default
- **Provider Viewer (Invited member):** Read-only scoped dashboards
- **Portal Verification Admin (Platform team):** Approve/reject provider after KYB checks
- **Risk/Dispute Admin (Platform team):** Review fraud signals, suspend, resolve disputes within prescribed rules
- **Finance Admin (Platform team):** Reconcile, route approved payout instructions, refunds under maker-checker
- **Super Admin (Platform team):** Configure master rules, roles, feature flags; cannot bypass dual controls

## Screen inventory
- **Public website [Responsive site]:** Home, categories, trust/safety, provider join, pricing, FAQ, contact and policies
- **Requester [Web + native]:** Dashboard, case register, new case wizard, case detail, proposal inbox, agreement, checkout, milestones, disputes, support, account
- **Provider [Web + native]:** Dashboard, registration/KYB, member invites, opportunity list/map, proposal editor, active jobs, check-in, evidence, earnings, ratings
- **Administrator [Web first; mobile read-only optional]:** Control Tower, provider approvals, case moderation, categories, city coverage, risk queue, disputes, payment reconciliation, fees, reports, audit
- **Shared [Web + native]:** Sign-in/OTP, profile, document viewer, notification centre, chat, permissions, preferences and account deletion

## Workflow and payment state models
- **Case:** Draft → Submitted → Under Review → Published → Shortlisting → Award Pending → Funded/Assigned → In Progress → Awaiting Acceptance → Closed (Resolved/Partial/Unresolved/Completed) | Cancelled | Disputed
- **Provider:** Draft → Submitted → Identity Review → Compliance Review → Clarification → Approved / Rejected / Suspended / Reverification Due
- **Proposal:** Draft → Submitted → Clarification → Counteroffer → Accepted / Rejected / Withdrawn / Expired
- **Engagement:** Draft → Agreed → Funding Pending → Funded → Active → Milestone Review → Closed | Terminated | Disputed
- **Payment:** Created → Pending → Partner Confirmed → Allocated → Partially Settled → Settled | Refund Pending / Refunded | Dispute Hold
- **Milestone:** Not Started → In Progress → Submitted → Clarification / Approved / Rejected → Payout Requested → Settled

## Mandatory UAT acceptance cases
- **Framework:** Five modules render forms/tables/tabs/modal (web) and screen/sheet (app) using a single schema; global colour edit changes all surfaces.
- **Signup:** Corporate and individual complete separate workflows; SMS OTP expiry/resend/lockout works.
- **Provider:** Submitted → Admin approved; invite 5 team users; 6th blocked; revoked user denied API access.
- **Geo:** GPS permission denied still allows City B lookup; reverse-geocoded city can be corrected.
- **Matching:** Unverified or incorrect city/category provider cannot read case or submit bid.
- **Funding:** Unfunded assignment masks provider identity; cleared funded status unlocks; spoofed webhook does not.
- **Milestones:** Provider evidence → requester approval → partner payout; rejected/disputed evidence never triggers release.
- **Financial:** Duplicate webhook, retry and network timeout cannot create double payout; ledger reconciles.
- **Mobile:** Core journeys on both Android/iOS, using proper accessible native components and location permission rationale.
- **Safety:** High-risk prohibited categories blocked; fraud and incident cases manually actionable; complaint escalation tested.

## KPIs
- **Supply:** Approved active providers / city / category; Listings eligible for matching; member seats usage
- **Demand:** Requests created, approved/published, expired; Case completion rate by vertical
- **Marketplace conversion:** Median time to first bid; bids per case; award rate; funding conversion; Revenue per completed case; repeat requester rate
- **Payments:** Payment success; refunds; unreconciled events; payout completion time; No misleading escrow claims
- **Trust:** Provider verification turnaround; flagged fraud; confirmed incidents; upheld complaints; High-risk service volumes and restrictions
- **Product quality:** Crash-free sessions; OTP success; page performance; mobile app review readiness; Accessibility and shared-component regression defects

## Risk register
- **Payment product mismatch:** Selected gateway might support split settlements but not long-term milestone custody. **Mitigation:** Do contract-level feasibility proof in G0; adapt promise to supported product; no in-house wallet.
- **Legal services:** Advocates have restrictions on advertising/solicitation and fee sharing. **Mitigation:** Separate legal module; do not launch unrestricted advocate bidding or commission design until counsel clearance.
- **Medical/family safeguarding:** Persons receiving assistance may be vulnerable; ordinary workers are not clinical escorts. **Mitigation:** Risk-tiered provider screening, informed consent, incident escalation; exclude emergency/child/high-dependency transport at pilot.
- **Fraud and reputation:** False identities, collusion, invented recoveries, GPS spoofing and off-platform payments. **Mitigation:** Provider KYB, verified outcome metrics, human risk review, partner payment verification, multi-source evidence.
- **Privacy and GPS:** Sensitive beneficiary and financial data; inaccurate location detection. **Mitigation:** Just-in-time permission, minimum necessary fields, manually selectable city, restricted exact coordinates.
- **Design drift:** Individual developers may implement independent CSS and form logic. **Mitigation:** Central tokens, schema renderers, codeowner approvals, lint checks, visual regression gates.
- **Mobile release rejection:** Store privacy, deletion, location and payment wording can cause review issues. **Mitigation:** Early store review checklist and in-app privacy/account-deletion feature.

## Sources / implementation references
- RBI Payment Aggregator Directions, 2025: https://www.rbi.org.in/ — Payment aggregator, merchant due diligence and escrow framework; verify selected PSP arrangements.
- MeitY — Digital Personal Data Protection Rules, 2025: https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa — Privacy requirements and staged effective dates; obtain current legal review.
- TRAI — Advice to Senders: https://www.trai.gov.in/advice-to-senders — India SMS OTP registration / sender / template requirements.
- Google Maps Platform — Reverse Geocoding: https://developers.google.com/maps/documentation/geocoding/reverse-geocoding — City detection from coordinates is approximate; require user verification.
- Android Developers — Request Location Permissions: https://developer.android.com/develop/sensors-and-location/location/permissions — Runtime permissions, approximate/precise and foreground/background distinctions.
- Apple App Review Guidelines: https://developer.apple.com/app-store/review/guidelines/ — Privacy, location usage, account deletion and store acceptance.
- Google Play — Account Deletion Requirements: https://support.google.com/googleplay/android-developer/answer/13327111?hl=en — In-app and external account deletion pathway and data-safety disclosures.
- Government of India — Regulation for Online Legal Services: https://www.pib.gov.in/PressReleasePage.aspx?PRID=2043470 — Restrictions on advocate advertising/solicitation relevant to open legal-services bidding.