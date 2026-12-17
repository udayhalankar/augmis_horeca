# RECLAIM pilot scope

Status: **decisions confirmed, stages 1 and 2 built**, 9 December 2026. Source: `reclaim/RECLAIM_Roadmap` v1.0 (31 October 2026).

RECLAIM is a marketplace for trusted business services, built as a module inside NexaHORECA. This pilot proves one complete flow, from posting a case to paying the provider, for two lower-risk services. Payments are simulated until a payment partner is signed (see `RECLAIM-PAYMENT-PARTNER-CHECKLIST.md`).

## 1. Decisions

| Topic | Decision | Status |
|---|---|---|
| Where it lives | A module in NexaHORECA, with its own menu, tables and permissions | Agreed |
| Services | Business payment follow-up; local business errands and inspections | Agreed |
| Who can post | Registered businesses only | Agreed |
| Revenue | Commission on each funded milestone, set by an admin. No posting fee | Agreed |
| Starting commission | 10%, taken from the provider's payout | Agreed |
| Pilot cities | Mumbai, Pune, Bengaluru, Hyderabad, Nashik, Nagpur, Satara, Kolhapur, Ahilyanagar (Ahmednagar), Chhatrapati Sambhajinagar (Aurangabad). An admin can change the list | Agreed |
| Provider does not respond | The request goes to the next nearest approved provider (section 5, rule 2) | Agreed; the 24-hour limit is a proposed default |
| Requester does not respond to submitted work | A RECLAIM manager decides (section 5, rule 1) | **To confirm** |

## 2. Services

**Business payment follow-up.** The provider contacts a business about overdue invoices, reconciles the account and records commitments to pay.
- The provider never collects or receives the overdue money. The debtor pays the requester directly.
- Only undisputed invoices between businesses. No threats, home visits or contact with family, neighbours or other third parties.
- Fees are fixed per milestone. There are no success fees in the pilot.

**Local business errands and inspections.** Document pickup and drop, and site or property inspection with a photo report.
- No cash, valuables, hazardous goods, people or animals.
- No entry without the occupier's or owner's permission.

## 3. People and what they can do

| Role | Can do |
|---|---|
| Requester | Register a business, post cases, compare proposals, award, fund, approve or dispute work |
| Provider owner | Register, choose services and cities, bid, do the work, manage up to five team members |
| Provider team member | See and work on cases assigned to them. No bank or payout details |
| RECLAIM reviewer (staff) | Approve requesters and providers, review cases before publication |
| RECLAIM finance (staff) | Payments, refunds, payouts and reconciliation |
| RECLAIM manager (staff) | Services, cities, commission, disputes, suspensions |

Requesters and providers cannot see any NexaHORECA data. Existing NexaHORECA users see RECLAIM only if given a RECLAIM role.

## 4. The flow

| # | Step | Rule |
|---|---|---|
| 1 | Business registers; staff approve it | GSTIN format and check digit are tested; staff confirm it on the GST portal |
| 2 | Provider registers; staff approve it | Cannot see or bid on any case before approval |
| 3 | Requester posts a case | Declares it has the right to act and to share the documents |
| 4 | Staff review the case | Prohibited or unclear cases are returned or rejected with a reason |
| 5 | Case is published | Only approved providers for that service and city see it, with names, contacts, exact addresses and original documents hidden |
| 6 | Providers propose | Milestones, fees, dates, exclusions and a conflict-of-interest declaration |
| 7 | Requester compares and awards | Both sides accept the same agreement version, which then cannot be edited |
| 8 | Requester funds the first milestone | Work starts, and contact details unlock, only after the payment is confirmed by the server |
| 9 | Provider submits work with evidence | The submission is locked while it is being reviewed |
| 10 | Requester approves, asks for changes or disputes | A disputed milestone cannot be paid out |
| 11 | Finance releases the payout | A second person approves. A milestone can be paid only once |
| 12 | Case closes with an outcome | The outcome is recorded separately from payment |

Each later milestone is funded before its work starts.

### Statuses

- **Case:** draft → in review → published → awarded → in progress → closed. Also: returned, rejected, cancelled.
- **Proposal:** draft → submitted → accepted. Also: withdrawn, declined, expired.
- **Milestone:** not started → funded → submitted → approved → paid out. Also: changes requested, disputed, refunded.
- **Payment:** created → pending → confirmed → released. Also: failed, refund pending, refunded, on hold.

## 5. Rules filling gaps in the roadmap

1. **No reply to submitted work.** The requester has 7 days. Reminders go out on days 3 and 6. After day 7 the case goes to a RECLAIM manager, who decides from the evidence and records the reason. Money is never released automatically.
2. **No reply from a provider.** A provider offered a case has 24 hours to respond. The case then goes to the next nearest approved provider for that service, measured in a straight line between city centres. An admin can change the time limit.
3. **Proof of recovered money.** Recovered sums never pass through RECLAIM, so the pilot does not publish "amount recovered". The requester may record an outcome, shown as *stated by the requester*.
4. **Commission.** The rate is copied onto the agreement when it is awarded. Later changes do not affect it.
5. **Cancellation.** Before funding: free. After funding and before work is submitted: staff decide the refund from the agreed cancellation terms.
6. **Wording.** Screens say "secured service payment", not "escrow", unless the signed partner and a lawyer approve that word.

## 6. Use of NexaHORECA

| Need | Approach |
|---|---|
| Sign-in, roles, sessions, audit history | Reuse |
| Approvals | Reuse the Approvals menu, so staff have one inbox |
| Evidence files | Follow the encrypted attachment approach used in Customer Service. The shared Documents module does not accept uploads from external users |
| Notifications and reminders | Reuse. Email sending must be configured before outside users join |
| GSTIN check | Reuse the check built for the supplier finder |
| Payment simulator | Follow the customer-auction marketplace pattern |
| RECLAIM sign-in | A separate page. The existing staff login page is not changed |
| Forms | Full pages, as in the rest of NexaHORECA, instead of the roadmap's pop-ups |

Each RECLAIM table carries the company it belongs to, and every request is checked on the server for role, ownership and assignment.

## 7. Not in the pilot

Individual requesters; unclaimed assets, forgotten funds and returnable assets; medical, child, emergency or legal services; success fees; subscriptions; SMS codes; live GPS check-in; the mobile app; automatic fraud scoring; public ratings; counteroffers (a provider can revise a proposal until the closing date).

## 8. Build stages

| Stage | Delivers | Finished when |
|---|---|---|
| 1. Foundation | Module, roles, tables, services, cities, commission setting, RECLAIM menu and sign-in | A RECLAIM user cannot open any HORECA screen or data, and the reverse |
| 2. Registration | Requester and provider registration, staff approval, team invitations | An unapproved provider cannot bid; a sixth team member is refused |
| 3. Cases and proposals | Posting, review, publication, matching, proposals, comparison, award | Providers from another city or service cannot read a case; hidden details never leave the server |
| 4. Funding and work | Simulated payments, unlocking, evidence, milestone review | An unfunded case reveals no contacts; a forged payment message changes nothing |
| 5. Payouts and disputes | Two-person payout, refunds, disputes, reconciliation, reminders | A repeated or delayed message cannot pay twice; a disputed milestone cannot be paid |
| 6. Dashboards and pilot check | Dashboards for each role, full end-to-end tests, demo data | The complete flow passes for both services |

## 9. Changes agreed on 11 December 2026 (stage 3)

These replace the earlier "businesses only" and "every case reviewed" decisions.

| Topic | Decision |
|---|---|
| Who can register | Anyone: a person or a business. One account can both ask for services and offer them |
| Asking for services | Free, and possible at once after registering. No approval needed |
| Offering services | A separate application: PAN (kept encrypted), photo ID for people, proof of training for priests, services and cities. Staff approve it. A business whose GST check passes can be approved automatically |
| Services | Staff add services and choose a group and a pricing model. Suggested temple, ancestral, shanti, home-ceremony and family-care services are loaded switched off |
| Pricing: commission | Vyapar Sahayata (Business Errands): paid through RECLAIM with commission; contact details are exchanged after secured payment (stage 4) |
| Pricing: subscription | Poojas, rites and similar: providers pay a monthly subscription (₹499 to start, set in Setup); requesters post free; the two sides settle the service fee directly. Contact details are exchanged when the requester chooses a provider |
| Case review | Requests go live at once unless an automatic rule flags them (risky words such as "guaranteed results" or "vashikaran", contact details in the public text, more than 3 requests in a day, a budget of ₹2,00,000 or more). Flagged requests wait for a reviewer |
| Matching | A request is shown to approved providers working in its city; while nobody responds, each response window adds the next nearest city |
| Subscriptions | Recorded by RECLAIM Finance or a Manager until online payment is added |
| Mobile | The portal is phone-first (bottom tabs). The mobile app follows, on the same API |

## 10. How stage 2 works

- **One company runs RECLAIM.** Only one company can have RECLAIM open, so the public sign-up page needs no company address.
- **Registration** (`/reclaim-register`, linked from the RECLAIM sign-in) is open only while RECLAIM is open. The business chooses requester or provider. It gives its GSTIN (format and check digit tested), address, city, contact and mobile number. A provider also gives its services, working cities and experience. Both accept the safety rules. The owner can sign in at once and sees the review status.
- **Automatic GST check** (Cashfree Secure ID, `POST /verification/gstin`). Each registration, and each corrected one, is checked against the GST register. If the GSTIN is active and the legal (or trade) name matches, the registration is approved at once, with no staff step; an admin can switch this off in RECLAIM setup. A cancelled or unknown GSTIN, a different name, or a check that could not run (Cashfree not set up, IP not whitelisted, no balance) leaves the registration waiting for a reviewer, who can press *Check GST again* or confirm by hand on the GST portal.
- **Staff review** (RECLAIM → RECLAIM registrations): approve, return for changes, or reject. Suspend and reinstate apply to approved businesses. Approval needs the reviewer to confirm the GSTIN on the GST portal. Every other decision needs a reason, which the business sees. Each decision is recorded in the registration's history.
- **Until approved**, a business can do nothing in RECLAIM. A returned business corrects its details and sends them again. Approved details are changed only by RECLAIM, by returning the registration.
- **Provider teams.** The owner of an approved provider invites up to five members. Open invitations count toward the five; expired ones do not. Email is not configured, so the owner copies the invitation link, which works once and expires in 7 days. Members cannot see the business details or the team. Removing a member ends their sign-in at once.
- RECLAIM requesters and providers do not appear in NexaHORECA user administration and cannot be changed there.
- **Not yet built:** RECLAIM decisions do not appear in the Approvals inbox, and emails are not sent. Registrations are not rate-limited per visitor, because the web server passes requests on from one address; they are limited to 20 an hour in total.

## 11. Needed before real customers use it

These are outside the software build:
- A signed payment partner and a successful test settlement.
- Legal advice on payment follow-up conduct, the agreements, tax on commission, and India's data protection rules.
- Email sending configured, then SMS codes if required.
- Virus scanning of uploaded files.
- Named people for provider checks, finance and disputes.
- A security review, because the module opens NexaHORECA to outside users.

## 12. Payment, completion and disputes (agreed 12 December 2026)

These replace "the two sides settle the fee directly" for subscription services: every service now goes through RECLAIM payment.

| Step | What happens |
|---|---|
| Choose and pay | Choosing a provider takes the agreed price from the requester. RECLAIM holds it. Contact details are then exchanged. In the pilot the payment is **simulated** (reference `SIM-…`); no money moves |
| Proof of completion | When the work is done, the provider uploads proof (photos, PDFs, up to 8 files of 10 MB, HEIC converted) and marks the job complete. The requester is emailed |
| Review window | The requester has `review_days` (7, set in Setup) to download every proof file and accept, or raise a problem. Reminders go out on the `reminder_days` (days 3 and 6) |
| Acceptance | On acceptance, or automatically when the window ends, the payment is released: in full for subscription services (the provider already pays a monthly fee), less the commission (10%) for commission services |
| File removal | Proof files are removed when the window ends. Files in a dispute are kept until it is decided, then for another `review_days` |
| Disputes | The requester (while the job is in progress or awaiting approval) or the provider (while in progress) raises a problem with a reason. The payment stays held. The other side can reply; both can add evidence |
| Arbitration | Staff (RECLAIM → RECLAIM disputes) assign each dispute to a user with the **RECLAIM Arbitrator** role, who is not a member of either account. The arbitrator signs in at `/login` or `/reclaim-login`, sees only disputes assigned to them, and records how much the provider receives (₹0 to the full amount, before commission) with reasons. The rest is refunded. The decision is final and both sides are emailed |

To make someone an arbitrator: Users → the person → role *RECLAIM Arbitrator* (it grants nothing else). An outside arbitrator gets a user account with only that role.

**Before real money:** holding a customer's money and paying it out later needs a payment aggregator with split or escrow settlement (for example Cashfree Easy Split or Razorpay Route), plus legal advice on the agreements. Payouts are recorded as "released" but no bank transfer is made.

## 13. Mobile sign-in, locations, web meetings and request history

- **Sign-in by mobile number.** People enter their mobile number and a 6-digit code. A number with an account signs in; a new number goes on to registration, which needs that verified number. Codes are hashed, last 10 minutes, allow 5 tries; at most 5 codes per number per hour, 30 seconds apart (settings `RECLAIM_CODES_PER_HOUR`, `RECLAIM_CODE_GAP_SECONDS`). Email and password still work for accounts that have them (test accounts, staff).
- **SMS is simulated** until a provider (MSG91 or Twilio, with DLT registration in India) is connected through `SMS_PROVIDER`. Outside production the code is shown on screen and written to the server log.
- **Staying signed in.** RECLAIM people (not staff) stay signed in on their phone for `RECLAIM_APP_SESSION_DAYS` (180), not ended by idleness. Signing out ends it.
- **Locations.** Registration requires the phone's location (staff only, for fraud checks). Posting a request records it if the person allows (staff only). The provider must tap *Start service*, sharing their location; while the service runs their page sends it every 30 seconds and the requester sees the latest position. Sharing ends when the job is marked complete; staff keep the trail. In the Android app the app reads the location itself.
- **Web meetings.** After payment either side can set a meeting: paste a link (Google Meet, Zoom, WhatsApp) or let RECLAIM create a Jitsi room. The other side is told and both see *Join meeting* on Home and on the request. A RECLAIM-hosted meeting service needs an https server and is for later.
- **History.** Every request keeps a history line for each event (posted, published, responses, choice and payment, meeting, service started, proof, completion, disputes and decisions). The requester, the chosen provider, staff and the arbitrator each see what concerns them; providers not chosen see only their own lines. No contact details or exact locations appear in it.
- **Home.** A completed request leaves Home once the requester has opened it.

## 14. Deposit, registered details and Home updates

- **Deposit after choosing.** Choosing a provider no longer takes the money at once. The requester then deposits the agreed price with RECLAIM, for every service. Until the deposit, no contact details are shared, the provider cannot start, upload proof or set a meeting, and the requester may still cancel (the provider is told). After the deposit the provider is told to start. RECLAIM holds the money until the requester accepts the completed work (or the review period ends), then releases it: in full for subscription services, less commission for commission services. A dispute divides it as the arbitrator decides. The deposit is simulated until a payment partner is connected.
- **Details come from registration.** A request no longer asks for a mobile number; the provider gets the number the requester registered with. Requests still ask where the service is (city, area or temple, exact address), because that is often not where the requester lives.
- **Home updates.** An update opened from Home is not shown there again. New news about the same request (for example, another response) is a new update and does show.

## 15. Places, provider suggestions, profiles and ratings (agreed 13 December 2026)

- **Places down to temples and villages.** Places are cities, towns or areas (an area or temple belongs to a town), each with a district and state, for example Vengurla (town) with Aravali, Redi and Shiroda (areas). RECLAIM ships with about 50 extra Maharashtra places, among them Konkan towns, the Ashtavinayak places and the big temple towns. Their map positions are approximate, so staff should check them. Staff add more one at a time, or many at once with **Import** (one line per place: name, kind, district, state, parent town, latitude, longitude, aliases).
- **Native place and places served.** A provider has one native place (from registration) and chooses the places they serve. The native place comes ticked but can be unticked. Requesters only see places that at least one approved provider serves for the chosen service.
- **Widening.** If nobody answers a request, it is shown to providers further away: 20 km more for each response window.
- **Suggestions.** An approved provider can suggest a service or a place that is not listed (up to 10 waiting at a time). Staff approve it (choosing the payment model for a service) or decline it with a reason. Once approved, it is available to everyone and added to the provider who suggested it.
- **Profile.** Each provider has a profile page (about, languages, experience, training, services, places, jobs completed and rating). A requester can open it only once that provider has responded to one of their requests. Phone, address, PAN and documents are never shown. Changing the training text clears the "checked" badge until staff check it again.
- **Ratings.** After the requester accepts completion, they can rate the provider 1 to 5 stars within 90 days, once per request. A comment is required for 1 or 2 stars. The provider can reply once. Staff can hide an unfair review with a reason. A hidden review drops out of the rating and the public profile, but both sides still see it, marked as hidden.
- **Finding a place on the map.** A provider suggesting a village, area or temple first searches OpenStreetMap (through RECLAIM's server, restricted to India; only the words typed are sent). Picking a result fills in the name as it is on the map, its kind, the nearest listed town and its real position, with a map preview. The point must be within 60 km of the town chosen. If the place is not on the map, the provider can type it in as before. The search is kept to one per second, as OpenStreetMap's free service asks. For heavier use, point `RECLAIM_GEOCODER_URL` at a self-hosted Nominatim; leaving it empty turns the map search off.
- **Cancelling and removing.** A request can be cancelled only until a provider is chosen. After that it is a commitment, and problems go to RECLAIM as a dispute. A cancelled (or rejected) request can be removed from the requester's list. RECLAIM keeps the record and its history.
- **Pickers everywhere.** Dropdowns in RECLAIM (country, service group, kind of place, payment model and others) open the same sheet as services and places. Checkboxes are cards that light up when ticked.
- **Every Indian city and town.** The place list includes all 36 states and union territories with about 7,250 cities and towns (500 people or more) from GeoNames (geonames.org, CC BY 4.0), in `services/api/app/reclaim/data/`. Each company gets them once, automatically. RECLAIM's own entries (and their spellings) win where both have a place; villages and temples too small for GeoNames come from RECLAIM's list and provider suggestions. Place pickers open on the list of states, then a state's places by district; search covers all of India and knows other spellings (Margao finds Madgaon, Panjim finds Panaji). Home shows only places with providers. To refresh the data, run `build_india_places.py` and bump `PLACES_VERSION`.
- **Post office areas.** About 155,000 India Post areas (e.g. Andheri East 400069, Ghatkopar West 400086) from the GeoNames postal codes file (CC BY 4.0) are in one shared table, `reclaim_localities`. In registration, account details and "Places you serve", search finds them by name or PIN under "Post office areas"; picking one adds it to the company's places as an area under the nearest city or town within 40 km. Many large-city areas only have the district's centre as their location. To refresh, run `build_india_localities.py` and reload the table.
- **Temples and places of worship.** 32,627 temples, gurudwaras, Jain and Buddhist places of worship are in one shared table, `reclaim_temples`. Sources: a hand-checked list of about 120 well-known temples (Ashtavinayak, Jyotirlingas, Shakti Peeths, Char Dham and major temples in each state; 123 entries, also searchable by other names such as Ambabai or Trimbak), Wikidata (CC0) and OpenStreetMap (ODbL, "© OpenStreetMap contributors" is shown in the place sheets). Maharashtra has 3,293. Search in "Places you serve" and registration finds them by name, other name or town under "Temples and places of worship"; picking one adds it as a place of kind `temple` under the nearest city or town within 40 km. On the request form, "Where" also searches temples and post office areas; a provider who serves a town also serves the areas and temples in it, so a request at Kalaram Temple reaches Nashik's providers at once (the form says when no provider works there yet). "Area or temple" suggests temples within about 25 km of the chosen place. Dakshina is a service: a provider offers it at the temple and gives the temple's receipt; SevaSutra does not pay temples directly. To rebuild, edit `app/reclaim/data/curated_temples.tsv`, download the OpenStreetMap and Wikidata lists, run `build_temples.py <osm.tsv> <wikidata.csv> [report]`, and reload the table.
- **Service editor.** In Setup, adding or editing a service opens a window; labels sit above the fields, one-line fields and pickers are the same height, and the window closes once saved.
- **Service rows.** Each group shows one row of equal cards (three across, two on a phone) with see-through left and right arrows over the row's edges. "More" opens a window with every card in the group.
- **Brand: SevaSutra.** People using the portal and the Android app see the name SevaSutra (screens, page titles, messages, SMS and emails). The code, database, staff screens in NexaHORECA and staff role names keep the name RECLAIM. The Android app is "SevaSutra" with the Play Store ID `com.sevasutra.app`, which can never change once published (the Java package stays `com.reclaim.app`). Planned web address: seva-sutra.com.
- **Seva group names.** Mandir Seva (Temple Services), Pitru Seva (Ancestral Rites), Shanti Seva (Dosh and Shanti Poojas), Griha Seva (Home Ceremonies). Family care and Other services keep their names.
- **Vyapar Sahayata.** Business errands (payment follow-up, inspections) have their own group, "Vyapar Sahayata (Business Errands)".
