# Step 14 — Notifications, Tasks & Exceptions

Open **Tasks & Exceptions** in the navigation, or visit
`http://127.0.0.1:4000/work`. The API remains on port 9001.

## Using the centre

- **My tasks:** create work using the button above the table. The common modal
  captures title, description, an existing colleague, due date/time and priority.
  Start, comment, complete or reopen manual work with a reason.
- **Exception centre:** generated operational tasks. Open one to see source
  facts, assignee, due date, escalation and history. Resolve its condition in the
  source workspace; evaluation closes it automatically. An active exception
  cannot be manually completed/cancelled to bypass the source workflow.
- **Team tasks:** managers assign authorized colleagues, reschedule, cancel
  manual work and escalate tasks within their business permissions.
- **Notifications:** personal messages with read/unread state and source links.
  The AppShell count and workspace refresh every 30 seconds.
- **Dashboard:** active, personal, overdue, unassigned, escalated and resolved
  counts, with active counts by exception type.
- **Exception rules:** administrators configure enablement, assignment role,
  due hours, escalation role/grace hours, expiry lead days and email enablement.
  Rule email defaults to in-app only.
- **Email outbox:** administrators see submission status and retry unsuccessful
  messages. Submitted messages cannot be manually resent through this action.

The mobile app provides personal/team tasks, exceptions, notifications,
dashboard, task creation, assignment, rescheduling, comments and lifecycle
actions. It uses the common searchable reference input and phone-local date/time.
Rule and outbox administration are available in the browser.

## Rule semantics

| Rule | Canonical evidence and resolution |
| --- | --- |
| Low inventory | Active products/warehouses; eligible unreserved WMS stock at or below a positive reorder level, including zero balance rows. Replenishment or deactivation clears the condition. |
| Overdue invoice | Posted customer invoices/opening AR with an explicit past due date and remaining balance from Finance aging after allocations. Collect or resolve in Finance. |
| Missed repeat order | Active customer/product repeat profile with expected reorder date in the past. Contact the assigned customer's executive; a newer accepted order or updated/disabled profile clears the condition. |
| Late PO | Approved/acknowledged/in-transit/part-received PO past due with quantity not yet QC accepted. Chase supplier and update receiving/QC. |
| Failed delivery | Delivery currently in failed status. Reschedule or complete its evidenced warehouse return. |
| Margin below floor | An unapproved quotation/order snapshot has a line below its margin floor. Expired quotations are excluded. Revise terms or obtain commercial approval. |
| Credit exceeded | Outstanding plus unbilled confirmed-order exposure exceeds the customer limit. Uses live Finance balances when active; stale legacy snapshots are not treated as current verified balances. Collect or obtain a reviewed policy change. |
| Document expiry | Non-rejected/non-superseded supplier documents and active supplier enrollments within the configured lead window. Replace and verify evidence or complete revalidation. |
| Unmatched invoice | Existing three-way match rejects an unapproved supplier invoice against its PO/QC-accepted GRNs. Resolve the mismatch before normal invoice approval. |

Tasks are operational follow-up, not another transaction database. Low-stock
tasks do not create extra purchase commitments or post stock. Existing
procurement demand stays canonical. Repeat-order tasks refer to existing sales
work; the evaluator does not generate another CRM call or repeat profile.

## Automation and integrity

`WORK_SCHEDULER_ENABLED=true` enables background evaluation in the running API;
`WORK_SCHEDULER_INTERVAL_SECONDS=60` is the default interval. Managers can also
choose **Evaluate exceptions**. No open browser/dashboard is required. The API
must remain running for continuous evaluation.

Dates use the company's configured time zone. Company-level database locks,
stable source keys and uniqueness constraints prevent duplicate tasks. Active
tasks keep their due date. A recurring condition reopens the same task with a
new episode/due date. Successful evaluation resolves disappeared conditions.
Disabling a rule preserves its open tasks rather than claiming resolution.

An existing responsible executive/buyer/planner is preferred when authorized;
otherwise the configured role, then an authorized owner is used. Without an
eligible person, work is explicitly unassigned and visible to authorized
managers. Evaluation repairs inactive/unauthorized assignments. Managers can
reassign to an existing authorized colleague.

After the due date plus grace hours, work escalates once per episode to eligible
members of the escalation role, with authorized managers as fallback. Manual
tasks have a 24-hour grace period. Managers can escalate sooner with a reason.
An audited reschedule resets the escalation clock.

Mutations use replay-safe commands and optimistic versions. A database trigger
protects immutable task history. Company, recipient, assignment and source
permissions are enforced on the server. Customer/supplier portal roles cannot
access internal work. Viewing an exception grants no source approval authority.

## Email and notifications

Task assignment, lifecycle changes, recurrence, resolution and escalation create
durable in-app notifications. Approval actions and requester status/clarification
updates use the same list. New internal complaint events also create in-app
messages; private customer emails retain their original complaint outbox and
tracking links, avoiding duplicate email delivery.

Email uses the existing local Resend SMTP settings and shared secure SMTP
submission. The email worker runs separately, so SMTP delays do not delay rule
evaluation. It claims rows with database locks, retries with backoff up to eight
attempts, uses stable Message-IDs and suppresses reserved example addresses.
**Submitted** means SMTP acceptance, not confirmed inbox delivery. Submission
is at-least-once if a process fails after provider acceptance but before commit.

Rule email enablement applies to future events, not old disabled messages.
Global `MAIL_ENABLED` and existing secure SMTP settings still apply. Personal
task and approval messages are email-ready; disabled global mail preserves
their in-app messages with an unconfigured email status. Delivery rechecks
recipient activity/access. Persisted errors never contain provider secrets.

## Demo and validation

Use the existing **NexaHORECA India Demo** logins downloaded from Data migration.
The initial Step 14 seed generated 26 low-stock tasks, 40 overdue-invoice tasks,
one late-PO task and one warehouse appointment task for Sneha Krishnan. Counts
change as source work is completed. Safely rerun:

```powershell
cd services/api
.venv\Scripts\python.exe -m app.work.demo
```

The script checks the designated demo company and completed opening cutover.
It changes no stock, accounting balances, prices or approval outcomes and does
not submit email. Reserved demo addresses are suppressed by the mail worker.

Verification artifacts are under `artifacts/step14-*`: API regression, tests of
all nine source rules, browser task/notification/narrow-screen flows, existing
approval and customer-service regressions, shared checks, TypeScript, lint,
production build, and Android/iOS exports. Live SMTP inbox delivery and physical
phone interaction are not claimed by these automated checks.

### Recorded results

- Full API regression: **210 passed**; the final task/rule checks: **11 passed**.
- Browser: **6 passed**, covering the new work centre plus approvals and customer service.
- Shared API/client utilities: **35 passed**.
- Final workspace TypeScript and lint, patched Next.js production build, and
  Android/iOS Hermes exports passed.
- Live authenticated API9001/web4000 work endpoints passed. Alembic check reports
  no ungenerated changes. Demo inventory agrees with its ledger, Finance
  reconciles, and provisioning-company Finance remains inactive.
