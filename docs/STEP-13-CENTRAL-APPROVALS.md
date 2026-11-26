# Step 13 — Central Approval Engine

Open **Approvals** in the browser sidebar, or visit
<http://127.0.0.1:4000/approvals>. The Expo app's Approvals module opens the same
company-scoped inbox. Use existing logins; no passwords were changed.

## Manager workflow

1. Open **My approval inbox** and click **Refresh approvals** to include pending
   documents from existing modules. New transactional submissions are captured
   automatically; the background sweep also catches older pending records.
2. Filter by module, approval type or document reference. Open **Review details**
   to see the requester, source amount, exception summary, levels and history.
3. **Approve**, **Reject**, or **Return for clarification**, providing a reason.
   Approval of an intermediate level records a decision without posting the source.
4. A different eligible person reviews the next level. The final level runs the
   original business validation and posting inside the same transaction.
5. Requesters use **My requests** to answer clarification. Their response resumes
   the current level. If the underlying facts need correction, revise the source
   document and submit it again; earlier levels cannot carry over to changed facts.
6. Use **History** for completed/superseded requests, **Process approvals** for all
   requests you can access, and **Dashboard** for pending, overdue, clarification,
   approved/rejected counts and outstanding work by module.

Source workspaces remain available for supporting documents and specialist actions.
Their existing review endpoints are compatibility entry points into this same
engine: a source-screen review cannot skip a configured level. An intermediate
source-screen review leaves the business document pending; the common inbox shows
the current level and full decision history.

## Connected processes

| Type | Source and final business checks |
| --- | --- |
| Discount/commercial exception | Quotation revision or draft Sales Order; current pricing, margin and terms are rechecked |
| Price | Proposed product standard selling price, price-list item price or customer-specific price |
| Credit limit | Proposed change to the canonical Customer Master credit limit |
| Credit exposure exception | Exact live Sales Order exposure; blocked customers and expired overrides retain their existing controls |
| Expense | Submitted CRM expense; claimant cannot approve their own claim |
| Supplier onboarding | Finance-validated application; procurement and Finance reviewers cannot provide final approval; validity date and compliance checks remain required |
| Requisition / award / PO | Canonical procurement documents; supplier eligibility, offer validity and source state remain mandatory |
| Supplier invoice / payment | Three-way match, outstanding payable and independent maker/checker rules remain mandatory |
| Stock adjustment / cycle count | Frozen stock variance, independent review and unchanged balance version; posting uses the Inventory Ledger |
| Finance | Credit note, refund, receipt, debit note, payment, banking documents; canonical Finance validation and journals |
| Return authorization | Existing customer-service RMA; independent authorization remains required |
| Logistics | COD verification and transporter freight review; canonical Logistics and Finance integration |

Approving an RMA does not dispose stock or issue money. Supplier approval does not
activate the supplier: activation and current compliance checks remain separate.
Stock disposal, bank reconciliation and migration cutover retain their specialist
evidence/reconciliation controls rather than being inferred from a generic approval.
Opening-stock postings during reconciled migration cutover use the existing
independent migration approval, not a second operational stock-variance approval.

## Configure an approval matrix

An Owner/System Administrator with `approvals.manage` opens **Approval matrix →
Create approval matrix**. Configure module, type, amount range, percentage range,
optional territory, priority and one to ten ordered levels. Each level has an
optional role, elapsed-hour deadline and optional escalation role. The company is
always taken from the signed-in user and cannot be supplied by a browser.

- Lowest numeric priority wins. Ties use creation time, then ID. Include an
  appropriate general rule beneath specific exceptions when configuring policy.
- All conditions must match. Amount bounds and percentage bounds are inclusive.
  A blank maximum amount has no upper limit. Percentage defaults to 0–1,000,000;
  configure a narrower range for a discount band.
- Commercial percentage is the highest line discount percentage. Price and credit
  proposals use the absolute percentage change from the current value (0 when
  the original value is zero). Proposed amount is the new unit price/credit limit,
  not a transaction total. Stock amount is absolute variance at standard cost.
- Territory applies where a canonical customer territory is available. Documents
  without a territory use company-wide routes.
- If no configured rule matches, the existing source approval permission requires
  one independent review. No request is silently auto-approved.
- A blank role means the source module's business approval authority. A named role
  is an additional restriction; it never grants source permission. For example,
  selecting Finance for an expense level does not grant expense approval to Finance.
  Grant that permission through Admin first or select an appropriate existing role.
- The route and matrix version are frozen when the request is captured. Matrix edits
  govern future requests. Existing requests keep their recorded route.
- Each level requires a distinct reviewer. The maker, assigned executive, and
  supplier-onboarding procurement/Finance reviewers are excluded as appropriate.
  Multiple people in the same role may review different levels.

**Request master change** stages price/credit changes without updating masters.
Select an existing record in the common single-input autocomplete and enter the
proposed value and business reason. Approval changes exactly that field on the
original master. A changed target version supersedes the proposal; submit a fresh
proposal using the updated master. When a matching price/credit matrix is active,
ordinary master/pricing edit screens require this proposal workflow for changes
to existing values. Initial record creation and permitted setup/import workflows
retain their existing authority. Operational quote/order exceptions remain subject
to the shared pricing service regardless of an approved master-price proposal.

## Delegation and escalation

Open **Delegation → Delegate approvals**, select a colleague, type and start/end
times, and record the reason. Delegations may last at most 90 days and can be
revoked immediately by their creator. The delegate must be active in the same
company and already hold the underlying business approval permission. The engine
checks the delegator's current eligibility at decision time. Delegation does not
chain. Both actor and principal are recorded and excluded from later levels;
neither can approve their own source document through delegation.

The background worker checks deadlines every minute. Overdue approvals are flagged
and become available to the configured escalation role, which must also hold the
source permission. The original eligible role may still act. Escalation does not
skip levels or auto-approve. Refresh also performs the sweep. This milestone's
escalation channel is the common inbox/dashboard; it does not send approval emails.
`APPROVAL_SCHEDULER_ENABLED=false` disables the worker for tests or maintenance.

## Data integrity and access

Requests reference canonical documents; they do not duplicate Sales Orders, POs,
stock movements or journals. Decisions are serialized by the existing company
lock, use optimistic versions and replay-safe command IDs, and commit atomically
with source posting. Changed document versions, live credit exposure and stock
valuation invalidate previous approval levels. Final source validations still run
when approving; a failed final validation rolls the decision back.

Company-scoped requesters see their submissions; qualified process approvers see
their process requests; approval administrators and authorized auditors can inspect
company history. Customer/supplier portal users cannot enumerate the internal
approval centre or staff. Audit events are append-only, protected against UPDATE
and DELETE by a PostgreSQL trigger. No application role receives another business
permission merely by being assigned an approval level.

## Demo and verification

`python -m app.approvals.demo` adds resumable examples only to the existing,
explicitly provisioned **NexaHORECA India Demo** company. It creates a ₹6,200 travel
claim reviewed at level one by Ananya Rao, awaiting independent final review;
a proposed 4% standard-price increase; a credit proposal returned by Meera Iyer
for trading references; and a rejected seasonal credit increase. Demo prices,
credit limits and opening balances are not changed by these examples. Existing
demo login downloads remain in Data migration.

Browser and native screens share API types and decision labels. Browser forms use
WorkspaceTabs, TableHeader, RecordTable, RecordDialog, FieldLabel, FormActions and
the common ReferenceInput. Native decisions use the same API and command issuer.
The shared `FormField` wrapper associates plain labels with native inputs/selects
and keeps the required asterisk beside the label, outside the control content.
Approval decisions require a connection; stale/offline decisions must be refreshed.
Android/iOS bundle exports establish compilation, not signed installations or
physical-phone acceptance. Device checks are recorded in MOBILE-DEVICE-CHECKS.md.

### Dependency issue discovered during validation

Next.js 16.4.3 reported a security advisory and stopped the automatically managed
development test server. The official [November security release](https://nextjs.org/blog/november-2026-security-release)
identifies 16.4.5 as patched, and [16.4.6](https://github.com/vercel/next.js/releases/tag/v16.4.6)
is an official subsequent patch. However, this environment's configured npm
registry currently reports 16.4.3 as `latest` and returns ETARGET/E404 for both
16.4.5 and 16.4.6. Installation attempts made no dependency-version changes.
The runtime patch remains unresolved; do not interpret functional test results
as a dependency security clearance. The dependency audit is retained locally in
`artifacts/step13-dependency-audit.json` for follow-up.

For Windows test-process isolation, `NEXAHORECA_E2E_REUSE=1` lets Playwright use
explicitly started project test servers rather than owning their shutdown.
`scripts/run-test-api.py` refuses the application database and requires a separate
database ending in `_test`; it disables mail and background schedulers. The
default browser-test configuration still starts its own servers.

### Recorded verification

- The 199-scenario full API run passed 198 checks and exposed a decimal-scale
  difference in the new credit-routing fingerprint. The correction passed all
  35 Approval/Sales checks, including the failing override scenario. Existing
  public credit-override fingerprints were preserved; central routing uses a
  scale-independent fingerprint of the same dependency IDs and versions.
- All 61 browser scenarios passed in the complete managed-server run, including
  two independent approvers updating a credit limit, modal matrix configuration,
  rejection of an unmatched staff reference, and the existing workflow regressions.
- All 35 shared checks, TypeScript, lint, Next.js production build and Android/iOS
  Hermes exports passed. Physical-device acceptance is a separate check.
- Alembic reports no ungenerated schema changes. Authenticated API9001/web4000
  smoke checks pass. Demo inventory balances match its ledger, stock/Finance and
  trial-balance differences are zero, and the provisioning company's Finance
  remains inactive.

### Dependency follow-up (22 November 2026)

The Next.js update described above is now installed: the web application builds
and runs on Next.js 16.4.6. Step 14 checks include the successful patched
production build, type checking and lint. This is not a claim that every
transitive dependency has a clean security audit.
