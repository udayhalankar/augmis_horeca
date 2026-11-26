# Step 12 — Customer Service & Returns

Staff workspace: http://127.0.0.1:4000/service. Business customer workspace:
http://127.0.0.1:4000/support, also linked from the storefront and native shop.

## Register and track a complaint

1. Open **Customer service → Cases & returns → Register complaint**.
2. Search and select the correct confirmed Sales Order. The form displays its
   customer, delivery address, order status, item quantities, delivered base
   quantities, tax, totals and original invoices. Customer logins can select
   only orders belonging to their linked business account.
3. Choose wrong item, short delivery, damage, quality, billing or late delivery.
   Record priority, subject, detailed description and the actual complainant's
   name, email and phone. Email is required for complaint notifications.
4. Select the affected items. Enter the affected quantity in the displayed
   **base UOM**, and describe the issue for each item. A wrong-item complaint
   also requires a description of what was actually received.
5. Save. Open the case to attach up to ten PNG/JPEG photographs, 5 MB each.
   Evidence is validated, encrypted and available only to authorized users.
6. Assign an agent and update the case. Public messages appear in customer
   tracking; internal investigation messages remain private. The first actual
   public staff response stops the first-response clock.

Submission, public progress updates and successful closure queue separate emails
to the complainant and relevant company users. Billing routes to Finance,
delivery issues to Logistics, wrong-item/damage issues to WMS and quality issues
to Procurement, in addition to customer service agents and the assignee.

The confirmation email includes a private, unguessable tracking link. It requires
no portal account and reveals only public status/history, without internal notes,
contact data or order financials. A business customer can also sign in and view
all cases belonging to their business account. The tracking token stays in the
URL fragment and is forwarded in a header, rather than in server access logs.

## RMA, warehouse handling and resolution

1. Request an RMA from the case, using its affected order items and quantities.
   Another authorized manager must approve it. Existing return authorizations
   across cases count against the same actual delivered quantity.
2. Wrong-item returns require identification of the actual returned SKU with a
   compatible base UOM. Unidentified goods cannot be restocked by guessing a SKU.
3. Record physical receipt into a returns/hold bin. Partial receipts are supported;
   receipt quantities cannot exceed the approved RMA. Stock remains unavailable.
4. Inspect each receipt and record findings and evidence reference. Inspection is
   preserved in the case event history and cannot be silently replaced.
5. Choose disposition. **Restock** requires accepted inspection and an active
   storage bin in the same warehouse. **Scrap** and **Supplier Return** require
   manager authorization and actual disposal/dispatch evidence. Supplier Return
   also records the approved supplier. **Hold** records the reason and leaves
   goods unavailable; it does not count as a completed disposition.
6. Record root cause, resolution explanation and supporting reference. Financial
   resolutions require a different authorized manager from the case creator.
   For damage/quality/wrong-item claims, all affected goods must be received,
   inspected and finally disposed before a financial resolution is proposed.
7. A **credit note** uses the original order invoice and Finance's existing
   independent approval. Quantities are capped against posted and pending credits
   across the application. Base-UOM credits support returning part of a carton.
8. A **refund** first creates that credit note. Finance must post the credit,
   record a refund against available unallocated credit, independently approve
   its bank/cash evidence, and link the posted refund back to the case. Unpaid
   invoice credit is applied to AR; it cannot also be paid out as cash.
   For a partly paid invoice, the credit cancels unpaid AR and only the paid
   portion is refunded. Remaining case credit must be fully applied/refunded
   before closure. Split posted refunds remain linked through their parent credit
   and the case event records every refund ID.
9. A **replacement** creates a standard draft Sales Order through shared pricing,
   alongside a credit for the original invoice. Normal commercial, credit, WMS,
   delivery and invoice controls apply. Current agreed prices can differ from the
   original sale; Sales must review any difference. This is not an unpriced free
   goods order. Finance allocates any remaining customer credit normally.
   Replacements use the affected base quantity and current assigned executive,
   allowing part of a carton to be replaced without a fractional whole carton.
10. Close after the linked credit is posted, refund is posted/linked or replacement
    is delivered, and authorized return quantities have no unresolved hold stock.
    Closure records its explanation and sends the final notification. Closed case
    history and evidence remain accessible; a new issue uses a new case.

Short/late delivery complaints can be investigated without an RMA. Complete
remaining demand through the original order/delivery workflow; do not invent a
second physical return for goods the customer never received. Billing complaints
can close with a documented explanation or follow the original-invoice credit
workflow as appropriate.

## Accounting and traceability

Every return receipt, restock, scrap and supplier dispatch uses the canonical WMS
ledger. Receipt restores inventory at the original dispatch cost where available;
restocking preserves that cost, and scrap posts to stock variance. Supplier return
dispatch moves value to **Returned goods awaiting supplier settlement**, retaining
the supplier/RMA/evidence link. Procurement and Finance must pursue the supplier
credit separately; dispatch does not invent a payment or reduce AP automatically.
Wrong-item receipts identify and value the actual returned SKU against stock
variance; they do not pretend the expected SKU was physically returned. Investigate
and reconcile any original picking/count discrepancy through the normal WMS
controls. Return forms display the authorized actual SKU by code and name.

Cases retain original order-line references, RMA, WMS operation references,
inspection evidence, Finance credit/refund and replacement Sales Order IDs.
Commands use company locking, version checks and replay receipts. Case events
and uploaded evidence have database immutability guards. Opening migration locks
also apply to operational customer-service commands.

## SLA, dashboard and access

The dashboard reports open/closed cases, complaint categories, response and
resolution breaches, closed-within-SLA percentage, average resolution hours,
pending RMAs, return quantities/dispositions, root causes and notification status.
Return quantities across unlike UOMs are operational counts, not a valuation.
Customer case history is available from a selected case.

Owners/admins configure category SLAs in elapsed hours. High priority halves the
allowance, urgent priority quarters it. Waiting states do not pause the clock.
Existing cases retain their original deadlines. The worker escalates overdue first
response and resolution to internal users, once per breach type.

Customer service staff capture/assign cases; Sales managers and Finance can review
returns and initiate appropriate resolutions. Warehouse operators receive,
inspect, hold and restock. Operations managers can authorize evidenced destructive
dispositions. Owners/admins can manage policy and retry failed notifications.
Customers cannot see the internal dashboard, internal notes or other customers'
cases. All permissions are enforced on the API.

## Resend configuration and delivery status

Local `.env` uses `MAIL_ENABLED`, `MAIL_HOST`, `MAIL_PORT`, `MAIL_USERNAME`,
`MAIL_PASSWORD`, `MAIL_FROM_EMAIL`, `MAIL_FROM_NAME`, `MAIL_USE_SSL`,
`MAIL_USE_STARTTLS`, `MAIL_TIMEOUT_SECONDS` and `FRONTEND_BASE_URL`.
Resend SMTP uses `smtp.resend.com:465`, username `resend`, SSL enabled and
STARTTLS disabled. The password is a local Resend API credential. Use an approved
sender on the verified domain. Never put credentials in documentation or logs.
NexaHORECA keeps its own `DATA_ENCRYPTION_KEY`, JWT and session settings.

The transactional outbox commits with the case event; a background worker checks
every 30 seconds when `SERVICE_SCHEDULER_ENABLED=true`. Submission failure retries
with backoff, then stays visible as failed. Policy managers can requeue it. Mail
disabled/missing configuration is visible; it is never reported as sent.
Reserved example-domain sample recipients are suppressed, including with live
mail enabled. Real case recipients use the configured provider.

**Submitted** means SMTP accepted the message, not confirmed inbox delivery.
SMTP retries are at least once: a crash after provider acceptance can cause a
duplicate despite a stable Message-ID. Resend delivery/bounce webhooks are not
configured by this step; the AUGMIS webhook secret is not reused.

## Demo and validation

`python -m app.customer_service.demo` adds resumable examples only to the existing
**NexaHORECA India Demo** company. It requires the Step 20 demo and completed
delivery scenarios. It includes all six complaint categories, investigation,
pending RMA and an inspected damage return with credit/closure. Existing demo
logins remain available through Data migration's demo-login download.

API tests cover the physical-return/credit chain, refund/bank approval,
replacement delivery, partial-carton credit caps, replay, customer isolation,
private notes, SLA escalation and notification failure. Browser tests cover
order-aware capture, private tracking, closure and customer/narrow-screen access.
Native screens use the same API and shared types; Android/iOS Hermes export does
not substitute for physical-device acceptance in MOBILE-DEVICE-CHECKS.md.

Verified results: the full API suite passed 185 tests; the final customer-service
and migration checks passed 15 tests. All 59 browser scenarios were covered: 55
passed in the full run and the four affected checks passed after correcting the
company-timezone default and development navigation wait limits. The focused
storefront/customer-service run also passed all nine scenarios. Shared tests
passed 35 checks. TypeScript, lint, Next.js production build, Android/iOS Hermes
exports, Alembic consistency and authenticated API9001/web4000 smoke checks pass.
Resend SMTP authentication passed without sending a test email. Six demo cases
cover all complaint categories; demo stock and Finance reconcile with zero
difference, and the provisioning company Finance remains inactive.

The regression checks also corrected storefront selectors that restored their
default when cleared, and migration cutover defaults now use company timezone.
