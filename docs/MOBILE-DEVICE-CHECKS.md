# Mobile device verification

Use an Android/iOS native development build with the configured API URL.
The PC loopback address cannot be used by a physical phone. Never put database
credentials or signing secrets in `EXPO_PUBLIC_` variables.

## Manual acceptance checks

1. Sign in online with a staff role. Verify that permitted modules match the
   browser and direct access to an ungranted module fails at the API.
2. Close and reopen the app. Verify secure session restoration and refresh.
3. Enable airplane mode after signing in. Add two field notes, force-close,
   reopen, and confirm the notes remain pending for the same account.
4. Reconnect with the app active. Sync once, then again. Verify exactly one
   server receipt per note and visibility under the same browser account.
5. Try signout with pending notes. Cancel to preserve them, or confirm to discard.
   Sign in with another user and verify the previous user's queue is not visible.
6. Open Device tools. Decline GPS, then allow it in Settings and retry. Verify
   coordinates/accuracy and that leaving the screen does not track location.
7. Decline camera access, retry after allowing it, capture a preview, and scan
   supported QR/EAN-13/Code-128 codes. Verify the camera closes when leaving.
8. Request notification permission explicitly and send a local test notification.
   This is a local permission/delivery check, not remote server push.
9. Expire/revoke a session on the server and reconnect. Verify sign-in is required
   and pending work is not submitted as another account.
10. Repeat on Android and iOS, including background/foreground transitions.

## Step 2 master views

1. Open Master Data and verify the catalogue matches the signed-in role.
2. Create a product/customer in the browser, refresh its native list, and verify
   the same code, name and fields appear. Search by code and name and page through
   records. Open details and confirm reference names, addresses and contacts.
3. Edit/block/deactivate a record in the browser and refresh the native detail;
   verify the update appears without creating another record.
4. Lose connectivity and confirm live master reads show an error and retry after
   reconnection. Master changes are not silently queued as offline commands.
5. Switch company/user and confirm no previous company's records remain visible.

## Step 3 pricing enquiry

1. Sign in as an internal sales user and open Price enquiry. Select a customer,
   product, quantity and optional product UOM; compare price, GST, discount, margin
   and approval reasons with the browser for the same channel/customer inputs.
2. Confirm account price-list assignment, product/customer promotions and carton
   quantity slabs match the browser. Try the CRM, Sales and Commerce entry points.
3. Change an input and confirm the earlier result clears. Verify fields cannot
   change while a calculation request is pending.
4. Lose connectivity and request a price. Confirm the app reports the connection
   problem, does not create an offline price/approval, and succeeds after retrying
   online. Sign out/switch accounts and verify prior selections/results disappear.

## Distribution boundary

The repository contains EAS development/preview/production profiles. Cloud builds,
signing credentials, app IDs in developer consoles, push credentials, TestFlight,
Google Play distribution and store submissions have not been performed.
Full native device behavior cannot be established by a TypeScript check or a
JavaScript bundle export alone.

Device tools photos remain local previews. CRM expense photos use the Step 4
authenticated upload workflow; product documents use Step 2 attachments.
Other document/POD workflows belong to later milestones. Background location is disabled;
continuous driver tracking would need a separately specified feature and tests.

## Step 4 CRM acceptance checks

1. As a manager, allocate a territory, assign a prospect and set its reference
   coordinates. As the executive, confirm the account appears in CRM choices.
2. Decline foreground GPS permission, retry from Settings, then record Start Day.
   Test poor accuracy, a stale clock, a position outside the radius and a correct
   position at the account. Confirm only the last one permits GPS check-in.
3. During an open visit, enable airplane mode and save notes on the device. Force
   close/reopen, confirm the same-account draft remains, reconnect and synchronize
   twice. Verify one update, preserved notes and no duplicate visit.
4. Change the visit notes in a second client before synchronizing a device draft.
   Confirm conflict retention and explicit server/device comparison before replace.
5. Record outcome and next action with a follow-up date, finish the visit and End
   Day. Verify server times, working hours and the follow-up in the browser.
6. Create an opportunity and sample against the visited prospect, then link its
   canonical new customer. Confirm current pipeline and converted-account metrics.
7. Create an expense, capture a receipt after camera readiness, upload it and
   submit. Check Android and iOS file transfer and authenticated image review;
   review PDFs from the browser. Another manager must approve; self-approval fails.
8. Sign out with a pending CRM note, sign in as someone else and verify it is not
   visible; sign back into the original account and review/synchronize it.

Step 4 receipt photos can be uploaded to private server storage while connected.
Device tools photos remain previews. CRM does not queue receipt photos, backdate
GPS attendance/check-ins, or enable background location tracking. These device
checks remain pending until performed on physical Android/iOS builds.


## Step 5 quotation/order acceptance checks

1. Open Sales Orders on Android and iOS. Select an assigned customer, product,
   quantity and UOM; save a quotation and compare its taxes, discount, totals,
   payment terms and delivery details with the browser.
2. Create a revision with a note and view the earlier version. Submit a margin
   exception; verify another manager can approve it and its creator cannot.
   Convert once and retry after a lost response; verify only one confirmed SO.
3. Prepare a new direct order while online, select all required references, then
   enable airplane mode and save it on device. Force close/reopen, sign back into
   the same account, reconnect and synchronize twice. Confirm one server draft
   and current repricing; confirmation must remain an explicit online action.
4. Switch accounts with a pending draft. Confirm it is hidden from the new user,
   survives for the original account, and never synchronizes under the new user.
   Block the customer before synchronization and verify needs-review retention.
5. Confirm a credit-held order. Finance verifies balances in the browser, then
   check/release credit on mobile. Test a changed exposure invalidating an earlier
   exception, and verify unauthorized/self-approval fails.
6. Record actual completed full-order handoffs as an authorized operations user.
   Verify evidence/attestation and sequential stages; these do not post stock.
7. Create a repeat draft, check current prices and reset approval, configure its
   existing consumption cycle, and verify the due CRM call appears in work plans.

These physical-device Step 5 checks have not yet been performed. JavaScript /
Hermes exports establish bundle compatibility, not native device acceptance.

## Step 6 customer storefront acceptance checks

1. As an administrator in the browser, enable a storefront, publish real products
   and explicit product images, create a separate Customer-role login and map it
   to a completed canonical customer with an active executive and agreed terms.
2. Browse the public catalogue on Android/iOS, search/filter categories and inspect
   product images. Confirm availability follows the shared WMS balances, with
   unverified status for products without inventory records. Private product documents must not be reachable publicly.
3. Sign in with the business login. Confirm automatic storefront routing, agreed
   product/cart pricing and GST, quantity precision and cart persistence after
   force close/reopen. Sign in on the browser and compare the same server cart.
4. Checkout with an alternate delivery address, PO/reference and agreed payment
   terms. Interrupt the response and retry; verify one canonical internal SO and
   a cleared cart. Check blocked/revoked accounts, price changes and stale cart
   versions cannot silently create another order.
5. View My Orders and delivery milestones, then explicitly replace the cart using
   Reorder. Verify current prices and changed/unpublished UOM/product rejection.
6. Create a branding enquiry, grant camera access, capture/upload a photo and
   request a quotation. Confirm five-file/type/size limits and draft locking.
   Upload PDF artwork in the browser. Link an approved offer as a manager and
   verify the customer sees its prices without margin/internal history.
7. View the business credit limit and dated verified balance. Load the in-app
   order activity statement. Confirm unavailable invoices are shown honestly;
   these activity rows are not a receivables ledger.
8. Sign out and sign in as another business. No previous account cart, order,
   enquiry or balance should remain visible. Returning to the first login should
   recover only its server data.

These checks remain pending on physical Android/iOS builds. No signing, app-store
submission, payment capture, automatic stock reservation or invoice posting is
claimed by Step 6.

## Step 7 — Warehouse on Android/iOS

1. Sign in with a real warehouse staff account; open Warehouse. Confirm only the
   role's permitted commands appear and sales/customer users are denied access.
2. Receive a supplier delivery into a receiving bin in product base units. Record
   shortage/damage, then inspect accepted/rejected/hold quantities. Put away only
   accepted goods and compare bin totals with the browser.
3. Open a credit-approved Sales Order, reserve stock, and check any shortage and
   procurement requirement. Confirm the public catalogue excludes reservations.
4. Pick selected reservation lines into an active dispatch staging bin in the
   same warehouse. Verify source bins, quantities, picker identity and timestamps.
5. Pack all picked lines, recording cartons, weight and reference. As a dispatch
   role, dispatch and compare stock ledger and the customer's order status.
6. Dispatch a warehouse transfer, verify In Transit is unavailable to sell, and
   receive it once at the destination. Also move unreserved stock between bins.
7. Count stock and submit a variance. Request an opening/loss adjustment. Verify
   the requester cannot self-approve and a second authorized reviewer can approve
   only an unchanged balance. Verify reserved stock cannot be written off.
8. Segregate held/damaged stock; inspect held goods before release. Confirm stock
   location/UOM guards prevent interpreting existing quantities differently.
9. Interrupt a stock-changing response and retry the unchanged open form. Confirm
   one operation/ledger posting. If the app is closed during an uncertain action,
   inspect Operations and the ledger before submitting a new command; these
   warehouse form command IDs are held in memory, not an offline stock queue.
10. Sign out/change company and confirm the previous account's stock and working
    form disappear. Check screen-reader labels, keyboard access, long product/bin
    names and scrolling on small Android/iOS screens.

These physical-device checks remain pending. JavaScript/Hermes export and browser
viewport checks do not replace signed native device acceptance. No new native
packages or permissions are needed for the warehouse forms.

## Step 8 — Procurement and supplier portal on Android/iOS

1. Provision real Buyer, Procurement Manager, Supplier and Finance users in the
   browser. Link the supplier login to the existing approved Supplier Master.
   Verify native login routes suppliers to their own portal and buyers to their
   normal workspace. No additional application test login was seeded.
2. Create a manual requirement or use a WMS shortage/reorder requirement. Submit
   a requisition, switch to a different approver, and approve it. Confirm another
   requisition cannot consume the same committed quantity.
3. Create an RFQ, select multiple suppliers using the native repeatable choices,
   and publish to portal inboxes. Check purchase/base-UOM conversions and date
   fields; unlike units must not be silently rounded. No email delivery is claimed.
4. Sign in as a linked supplier, open an invited RFQ, submit/revise its offer and
   verify no competitor bid or internal approval history appears. Compare prices,
   delivery, terms and landed costs from an authorized buyer account.
5. Recommend/approve an award, create/approve a PO, then have the supplier accept
   it. Check the frozen legal/ship-to details and pricing. No maker can approve
   their own requisition, award or PO, including an owner.
6. Submit an ASN with quantities, dispatch date, ETA, carrier and tracking
   reference. Update its location/ETA. This is recorded advice, not automatic GPS
   or a carrier tracking integration.
7. As warehouse staff, receive using the internal PO/ASN and PO-line selectors.
   WMS quantities are base units even when the PO uses cartons. Inspect and put
   away with the receipt-line reference. Check shortage, hold, rejection, damage
   and approved quarantine disposal leave consistent history and stock balances.
8. Submit an actual supplier invoice; run three-way match as Finance. Verify
   unaccepted quantities, over-billing, price/tax variance and an incorrect total
   remain held. Correct an unapproved invoice with its existing number/version.
9. Approve a matched invoice through another authorized user. Record only a real
   completed settlement and its evidence, then have another reviewer verify it.
   Check partial/full balance and supplier visibility of posted payments. The
   app does not send bank payments or post GL journals in this milestone.
10. Interrupt and retry the unchanged open form; verify one server record. After
    app termination during an uncertain request, inspect existing records before
    starting another command. Procurement changes are not queued offline.
11. Revoke supplier access/block the supplier, switch users/companies, and inspect
    invoice, PO and RFQ links. No prior supplier's working form/data should remain.
    Confirm readable labels, multiple-choice controls, keyboard handling, long
    document codes and small-screen scrolling on physical Android/iOS devices.

Physical-device acceptance remains pending. Web regression and native JS/Hermes
exports pass but do not constitute signed-device or app-store validation.

## Step 9 — Supplier registration and onboarding

Build a new development client/native app containing Expo SDK 58 document picker,
file system and sharing modules; an older installed native binary will not contain
the newly added modules. Physical Android/iOS acceptance is still pending.

1. From login, open Supplier registration / resume. Enter a configured company
   registration code, start an application and retain the private recovery key.
   Relaunch and reopen that code; verify SecureStore restores the application.
   Resume with the key on a different device without a staff login.
2. Enter company, PAN/GST declaration, registered address, contact, supplied
   categories and bank details. Confirm the account input is masked and the saved
   account displays only its last four characters. Test the keyboard, long names,
   multiple category selections, empty category masters and validation messages.
3. Select PDF, PNG and JPEG evidence using the system picker, including files
   from local storage/cloud document providers. Cancel the picker. Reject an
   invalid type, a file over 10 MB and expired evidence. Replace evidence and
   confirm prior versions remain superseded. Choose expiry dates when applicable.
4. Open a private document through the system share/view sheet. Verify the
   correct file and MIME type, app background/foreground behavior and temporary
   cache cleanup. Verify unauthenticated/cross-application downloads fail.
5. Submit and verify editing is locked. As a document reviewer, open Procurement
   → Supplier onboarding, inspect evidence and record verification. A buyer must
   not see bank proof or reveal account numbers. Finance can reveal the account,
   verify bank proof and hide it again.
6. Complete procurement review, finance validation and final approval using
   three different authorized people. Attempts to reuse a reviewer must fail.
   Test request corrections, updated details, invalidated decisions, rejection,
   short-lived evidence and approval dates beyond a document's expiry.
7. Activate the approved application. Verify one canonical supplier ID in
   Supplier Master and procurement. Resolve a duplicate through an evidenced
   link rather than creating another supplier. Reviewed identity/bank changes
   through Master Data must fail.
8. Link a real Supplier-role login. Check its portal onboarding status, start
   revalidation, open the prefilled public application and upload fresh evidence.
   Terminate during creation and resume using the stored key; after an uncertain
   staff command, inspect server history before starting another command.
9. Inspect expiring/expired alerts, including pagination and company timezone
   date changes. Expired enrollment must block new RFQ publication and PO
   creation/approval, while an existing approved PO remains receivable. Approve
   and activate revalidation and verify the supplier ID is unchanged.
10. Change users/companies and attempt another supplier's IDs/deep links. No
    prior account's internal review data or revealed bank account should remain.
    Verify online-only errors are clear; compliance changes are not queued in
    the field-work offline queue.


## Step 10 — Logistics (physical-device acceptance pending)

1. Link an active Driver login to Driver Master; set licence/expiry and a vehicle.
   Pack a real test SO in a test environment, plan a route and sign in as driver.
   Verify only assigned routes appear, date filtering and paging work, and another
   driver/company cannot read a stop or attachment by ID.
2. Open navigation and telephone links. Verify customer/address match the delivery
   snapshot and stop order matches the planned sequence.
3. Start the run with location permission granted, then denied. Test coarse/poor
   accuracy, stale fixes, time skew and a point outside the stop radius. Confirm
   a manager's audited coordinate correction permits a fresh check-in.
4. Capture a camera photo, rotate/background/foreground the app, upload and submit
   POD with receiver, actual base quantities and COD/reference. Verify private
   evidence, SO status and one WMS dispatch. Test browser drawn signature too.
5. Lose connectivity during upload/submission. Keep the form values, retry the
   same command and inspect server state after relaunch; there must be no second
   POD, COD receipt or inventory dispatch. POD is not an offline queued action.
6. Record partial and failed attempts, reschedule remaining quantities, deliver
   the balance or return it to warehouse hold. Confirm history remains and no
   returned quantity can also be delivered. End run only after all stops resolve.
7. Independently verify COD/freight as Finance. Verify driver cannot access company
   finance records, maker cannot self-approve, and original financial facts cannot
   change. Check OTIF/fill/cost denominators against known test deliveries.


## Shared autocomplete (physical-device acceptance pending)

In CRM, sales, pricing, warehouse and procurement forms, type in a reference field
and select a matching record directly below the input. Verify there is no separate
Choose/Search control, selected labels reload, and multi-select values appear as
removable chips. Type unmatched text into both required and optional fields and
verify inline errors and blocked submission. Clear and reselect, dismiss/reopen
the keyboard, scroll results, load another page and test selection after a slow
response. Verify taps select rather than merely dismissing the keyboard. An
unfinished lookup must also block saving an offline order draft.


## Step 11 — Finance (physical-device acceptance pending)

1. Use an authorized Finance user on both Android and iOS. Open Finance and switch tabs at narrow widths; verify the list's relevant create action opens one modal and reference fields use the shared searchable input.
2. Enter a receipt with an unmatched customer/bank search; verify it is rejected. Select actual records, record completed settlement evidence, save, and have another authorized user approve it. Check that self-approval is rejected.
3. Allocate a posted receipt across invoices for the same customer. Reconnect after an interrupted response and retry unchanged data; inspect history and verify one posting/allocation.
4. Deliver a partial quantity using the existing Logistics POD workflow. Verify the Finance invoice quantity, tax, remaining exposure, COD clearing and COGS; no duplicate invoice appears after refresh.
5. Enter a credit note/refund and supplier debit note/payment voucher. Verify caps include pending requests, independent approval and cash/overdraft checks.
6. Import a bank statement, match signed book entries, undo an open match with evidence, record a bank fee and independently close. Verify closed periods cannot be changed.
7. Open GST registers, aging, live credit controls and customer/supplier statements. Verify customer/supplier users cannot see another party's statement or Finance management screens.
8. Verify Finance commands fail clearly while offline and are not queued as financial postings. Check Android back/iOS modal close, keyboard scrolling and screen-reader labels.

Hermes exports and browser responsive checks do not replace this device acceptance or signed application builds.

## Step 20 — Data migration

Use a demo Finance/owner login on Android and iOS. Open Data migration from Home,
refresh projects, inspect batch counts/errors and load opening reconciliation.
Verify another company's project is unavailable. CSV preparation/upload and cutover
approval use the browser workspace; the native screen provides project/report review.
Use the normal native Finance actions to settle an imported opening payable, review
it as a different user and verify AP/statement balances. Physical-device acceptance
is pending; Hermes exports do not verify native keyboard, accessibility or networking.

## Step 12 — Customer service & returns

On Android and iOS, open Customer service with a staff login and Complaints & returns
from the customer shop. Search for an order, verify its customer/items/quantities,
record a categorized complaint and photograph, then reopen it and read the timeline.
Verify required fields, the keyboard and single-field record selectors on a small
screen. Select an authorized order item and receipt by name rather than entering IDs.
With warehouse and independent manager logins, verify RMA review, partial receipt,
inspection, hold/restock and the approved disposal workflow. Verify Finance credit,
refund and replacement links and that pending resolution prevents closure.
Customers must see only their account's cases and public history, without unit cost,
warehouse location, internal findings, internal notes or staff notification details.
Check expired-session recovery, failed upload/retry and network loss during save.
Do not promise offline financial/stock posting; these commands require connectivity.
Physical-device acceptance and signed builds remain pending.

## Step 12 — Customer service & returns

On Android and iOS, open Customer service with a staff login and Complaints & returns
from the customer shop. Search for an order, verify its customer/items/quantities,
record a categorized complaint and photograph, then reopen it and read the timeline.
Verify required fields, the keyboard and single-field record selectors on a small
screen. Select an authorized order item and receipt by name rather than entering IDs.
With warehouse and independent manager logins, verify RMA review, partial receipt,
inspection, hold/restock and the approved disposal workflow. Verify Finance credit,
refund and replacement links and that pending resolution prevents closure.
Customers must see only their account's cases and public history, without unit cost,
warehouse location, internal findings, internal notes or staff notification details.
Check expired-session recovery, failed upload/retry and network loss during save.
Do not promise offline financial/stock posting; these commands require connectivity.
Physical-device acceptance and signed builds remain pending.

## Step 13 approval inbox

On an Android phone and iPhone, sign in as two independent reviewers. Open Approvals, search for a pending record, inspect its source summary, approve the first level and verify that the source remains pending. Complete the next level with the second reviewer. Check clarification/response, rejection, delegation expiry, small-screen keyboard handling, long histories, network interruption and expired-session recovery. A disconnected or stale decision must not be treated as successful. These are physical-device acceptance checks, separate from TypeScript, Hermes exports and mobile-sized browser tests.

## Step 15 document checks

On a physical Android/iOS phone, sign into the India demo, open Documents,
select an existing related record, choose a PDF/image/Office file, upload and
renew it, and download both authorized revisions through the share sheet.
Cancel selection/upload and check that temporary files are cleared. Confirm
restricted documents and unshared/historical revisions stay unavailable to a
customer/supplier/driver login. Native exports validate bundling separately.

## Step 16 control tower checks

Open Control Tower with an authorized executive login, change the reporting dates, switch all eight sections, and drill from sales territory to customer to transaction. Check modal scrolling, pagination, unavailable Finance states and currency formatting on Android/iOS. Confirm a sales or external login cannot load executive data. Native bundle export and API/browser tests are automated; these interaction checks require a physical device.

## Step 17 report checks

On physical Android/iOS, open Reports, select each authorized function, apply dates and existing entity/role filters, group results, paginate and open a record. Export CSV and Excel through the share sheet, cancel sharing and verify temporary cache cleanup. Confirm a sales login cannot access finance reports. Bundle export verifies packaging separately from these device interactions.
